"""Owner-consented voice clone (28 Oct parity build). Off by default; nothing ships with a voice sample.

The ONLY way in: the workspace OWNER uploads a recording of THEIR OWN voice, ticks "this is my own voice", and types the consent
statement word for word. Then:
  * checks: owner role, consent + statement exact, 30 s to 5 min of audio, no named person in the file name;
  * the pitch demo (and any workspace without the switch) runs every check, records the consent decision and DISCARDS the audio;
  * a real workspace keeps the sample in its own data folder (0600, never in git, never served back) and sends it to the voice
    provider (ElevenLabs instant voice clone) only when live_voice_clone_enabled is ON (box-only switch) and a key is in the vault.
Revoking consent deletes the sample and (live) the provider voice. The voice agent never imitates anyone else: other voices are
the browser's / provider's stock voices.

Package 40 (binding and honest revocation):
  * a consent record is bound to the sha256 of the EXACT sample it was given for and to the named consenting person (the member
    themself: `person` must be their own username or display name). create_on_provider() re-hashes the stored sample and refuses on
    any mismatch, so a swapped file can never ride on an earlier consent. A `person` naming anyone else, or a file name / person
    naming a public figure, is refused.
  * revoke() claims a provider deletion ONLY after a readback (GET the voice) confirms it is gone. Anything else (switch off, no key,
    network error, the voice still readable) is reported as `deletion_unconfirmed` with the revoke request id, never as "deleted".
No real person's voice is used anywhere in this build's tests: fixtures are synthetic bytes."""
import hashlib, json, os, re, subprocess, tempfile, time, uuid
from pathlib import Path
from . import db, settings

STATEMENT = "I am the person speaking in this recording and I consent to a synthetic copy of my voice for this workspace."
SCHEMA = "CREATE TABLE IF NOT EXISTS voice_consents(id INTEGER PRIMARY KEY, username TEXT, statement TEXT, sha256 TEXT, seconds REAL, stored INTEGER, provider_voice_id TEXT, status TEXT, created REAL, revoked REAL)"
_ADDED = (("person", "TEXT"), ("revoke_request_id", "TEXT"), ("provider_deletion", "TEXT"))   # Package 40 columns, added in place on older DBs
NAMED = re.compile(r"m\s?bang|haynes|jeremy|fladlien|devin|gadzhi|tai\s?lopez|hormozi|obama|trump|musk|celebrity|biden|bezos|oprah|kardashian|ronaldo|messi|beyonc", re.I)
DELETED, UNCONFIRMED = "confirmed", "deletion_unconfirmed"

def init():
    db.x(SCHEMA)
    have = {r["name"] for r in db.q("PRAGMA table_info(voice_consents)")}
    for col, typ in _ADDED:
        if col not in have:
            try: db.x(f"ALTER TABLE voice_consents ADD COLUMN {col} {typ}")
            except Exception: pass

def _norm_name(s): return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

def consenting_person(user, person):
    """The named consenting person must be the member themself (username or display name). Anyone else is refused: the only voice
    that can ever be cloned is the member's own."""
    own = {_norm_name(user.get("username")), _norm_name(user.get("display"))} - {""}
    p = _norm_name(person) if person else None
    if not p: return user.get("display") or user["username"]
    if NAMED.search(person or ""): raise ValueError("That names another person. Only your own voice can be used.")
    if p not in own: raise ValueError("The consenting person must be you (your own username or display name). Nobody else's voice is cloned.")
    return person.strip()

def sample_hash(data: bytes): return hashlib.sha256(data or b"").hexdigest()

def verify_binding(cid, data: bytes):
    """True only when `data` is the exact sample the consent was recorded for."""
    row = db.q("SELECT sha256, revoked FROM voice_consents WHERE id=?", (cid,), one=True)
    return bool(row) and not row.get("revoked") and row["sha256"] == sample_hash(data)

def _dir():
    from . import connections
    d = connections._dir().parent / "voice_consent"
    d.mkdir(parents=True, exist_ok=True); os.chmod(d, 0o700); return d

def _wav_seconds(data):
    """Length of an uncompressed WAV read with the standard library, or None when `data` is not one (no audio tool needed)."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE": return None
    import io, wave
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            return w.getnframes() / float(w.getframerate()) if w.getframerate() else None
    except (wave.Error, EOFError): return None

def _duration(data, suffix):
    secs = _wav_seconds(data)
    if secs is not None: return secs
    import shutil
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):   # can't measure it -> say so plainly instead of a server error
        raise ValueError("That audio format can't be measured on this server right now. Upload the recording as a WAV file.")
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

def submit(user, data: bytes, filename, own_voice: bool, statement: str, person: str = None):
    """Record consent for ONE exact sample. The consent row carries the sample's sha256 and the named consenting person (the member
    themself); both are checked again before anything is sent to a provider."""
    from . import live_ops
    init()
    if user.get("role") != "owner": raise PermissionError("Only the workspace owner can set up a voice clone, and only of their own voice.")
    if own_voice is not True: raise ValueError("Tick 'this is my own voice' first.")
    if re.sub(r"\s+", " ", (statement or "").strip()) != STATEMENT: raise ValueError("Type the consent statement exactly as shown.")
    if NAMED.search(filename or ""): raise ValueError("That file name names another person. Only your own voice can be used.")
    who = consenting_person(user, person)
    if not data or len(data) > 25 * 1024 * 1024: raise ValueError("Upload 30 seconds to 5 minutes of your own speech (max 25 MB).")
    suffix = Path(filename or "sample.webm").suffix[:6] or ".webm"
    secs = _duration(data, suffix)
    if secs < 30 or secs > 300: raise ValueError(f"The recording is {secs:.0f} s: it needs 30 seconds to 5 minutes of your own speech.")
    sha = sample_hash(data)
    real = live_ops.real()
    stored = 0
    if real:
        f = _dir() / f"owner_sample{suffix}"; f.write_bytes(data); os.chmod(f, 0o600); stored = 1
    status_ = "consent recorded; sample checked and discarded (DEMO workspace)" if not real else ("consent recorded; ready to create on the provider" if gates()["ok"] else "consent recorded; provider switch OFF")
    cid = db.x("INSERT INTO voice_consents(username,statement,sha256,seconds,stored,status,created,person) VALUES(?,?,?,?,?,?,?,?)",
               (user["username"], STATEMENT, sha, round(secs, 1), stored, status_, time.time(), who))
    db.audit(user["username"], "voice_clone_consent", f"voice_consent:{cid}", json.dumps({"seconds": round(secs, 1), "stored": bool(stored), "sha256": sha[:12], "person": who}))
    return {"id": cid, "seconds": round(secs, 1), "stored": bool(stored), "status": status_, "gates": gates()["reasons"], "sha256": sha, "person": who}

def _stored_sample():
    return next(_dir().glob("owner_sample.*"), None)

VOICE_ADD_MODEL = "elevenlabs-voices-add"   # pricing-table key (ai_pricing.json) for one provider voice creation

def create_on_provider(user, cid, sample_sha256: str = None):
    """Owner-only; runs only with the box switch ON + key. Sends the owner's own consented sample to ElevenLabs, and ONLY the exact
    sample the consent was given for: the stored file is re-hashed and compared with the consent row (and with `sample_sha256` when
    the caller states which sample it means). Any mismatch is refused before a byte leaves the box."""
    from .live import net
    from . import connections
    init()
    if user.get("role") != "owner": raise PermissionError("owner only")
    g = gates()
    if not g["ok"]: raise ValueError("Not live: " + "; ".join(g["reasons"]))
    row = db.q("SELECT * FROM voice_consents WHERE id=? AND revoked IS NULL AND stored=1", (cid,), one=True)
    if not row: raise ValueError("no stored, unrevoked consent with that id")
    if row.get("username") != user["username"]: raise PermissionError("that consent belongs to another member")
    if sample_sha256 and sample_sha256.lower() != (row["sha256"] or "").lower(): raise ValueError("consent hash mismatch: that consent was given for a different sample")
    f = _stored_sample()
    if not f: raise ValueError("the consented sample is no longer stored")
    data = f.read_bytes()
    if not verify_binding(cid, data):
        db.audit(user["username"], "voice_clone_refused", f"voice_consent:{cid}", "stored sample hash does not match the consent")
        raise ValueError("consent hash mismatch: the stored sample is not the one this consent was given for; record consent again for this sample")
    import httpx
    from . import ai_ledger
    # Package 42: creating a provider voice is a paid provider action, so it goes through the mandatory spend gate (verified
    # pricing for 'elevenlabs-voices-add', an approval binding this tenant/member/purpose, room under the caps) or not at all.
    try:
        with ai_ledger.charge("elevenlabs", VOICE_ADD_MODEL, "call", 1, purpose="voice_clone", member=user["username"],
                              meta={"consent_id": cid}) as ch:
            with httpx.Client(transport=net._TRANSPORT, timeout=60) as c:
                ch.sent()
                try:
                    resp = c.post("https://api.elevenlabs.io/v1/voices/add", headers={"xi-api-key": connections.get("voice", "api_key")},
                                  data={"name": "Workspace owner (consented)", "description": f"Owner consent #{cid} sha256:{row['sha256'][:12]}"}, files={"files": (f.name, data)})
                except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                    ch.not_billed(f"connection never established ({type(e).__name__})"); raise
            if resp.status_code >= 400:
                if resp.status_code < 500: ch.not_billed(f"HTTP {resp.status_code}: refused")
                else: ch.outcome_unknown(f"HTTP {resp.status_code}: outcome unknown")
                raise ValueError(f"provider said HTTP {resp.status_code}")
            ch.settle(None, {"calls": 1})
    except ai_ledger.LedgerHeld as e:
        db.audit(user["username"], "voice_clone_spend_blocked", f"voice_consent:{cid}", getattr(e, "code", "held"))
        raise ValueError(ai_ledger.blocked_message(e)) from None
    vid = resp.json().get("voice_id")
    db.x("UPDATE voice_consents SET provider_voice_id=?, status='live voice created' WHERE id=?", (vid, cid))
    db.audit(user["username"], "voice_clone_created", f"voice_consent:{cid}", "provider voice created"); return {"ok": True, "status": "live voice created", "sha256": row["sha256"]}

def _provider_delete_and_readback(voice_id, api_key):
    """DELETE the provider voice, then READ it back. Returns DELETED only when the readback says it is gone (404); anything else
    (error, timeout, still readable) returns UNCONFIRMED with a short note. Never raises."""
    from .live import net
    import httpx
    url = f"https://api.elevenlabs.io/v1/voices/{voice_id}"
    try:
        with httpx.Client(transport=net._TRANSPORT, timeout=30) as c:
            d = c.delete(url, headers={"xi-api-key": api_key})
            if d.status_code >= 400 and d.status_code != 404: return UNCONFIRMED, f"delete HTTP {d.status_code}"
            r = c.get(url, headers={"xi-api-key": api_key})
        if r.status_code == 404: return DELETED, "readback 404"
        return UNCONFIRMED, f"readback HTTP {r.status_code}: voice still readable"
    except Exception as e:
        return UNCONFIRMED, f"readback failed: {type(e).__name__}"

def revoke(user, cid):
    """Revoke consent: the local sample is deleted; the provider voice is reported deleted ONLY after a readback confirms it.
    Otherwise the result says `deletion_unconfirmed` and carries the revoke request id for the Builder to follow up."""
    init()
    if user.get("role") != "owner": raise PermissionError("owner only")
    row = db.q("SELECT * FROM voice_consents WHERE id=?", (cid,), one=True)
    if not row: raise KeyError(cid)
    if row.get("username") != user["username"]: raise PermissionError("that consent belongs to another member")
    for f in _dir().glob("owner_sample.*"): f.unlink()
    rid = uuid.uuid4().hex
    provider, note = None, ""
    if row.get("provider_voice_id"):
        if gates()["ok"]:
            from . import connections
            provider, note = _provider_delete_and_readback(row["provider_voice_id"], connections.get("voice", "api_key"))
        else:
            provider, note = UNCONFIRMED, "provider not reachable from this workspace (switch OFF or no key): nothing was deleted there"
    if provider == DELETED: status_ = "revoked: sample deleted; provider voice deleted (readback confirmed)"
    elif provider == UNCONFIRMED: status_ = f"revoked: sample deleted; provider deletion_unconfirmed (request {rid})"
    else: status_ = "revoked: sample deleted"
    db.x("UPDATE voice_consents SET revoked=?, stored=0, status=?, revoke_request_id=?, provider_deletion=? WHERE id=?", (time.time(), status_, rid, provider, cid))
    db.audit(user["username"], "voice_clone_revoked", f"voice_consent:{cid}", json.dumps({"request_id": rid, "provider_deletion": provider, "note": note}))
    out = {"ok": True, "status": status_, "request_id": rid, "sample_deleted": True, "provider_deletion": provider}
    if note: out["note"] = note
    return out
