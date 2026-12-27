"""G4: error tracking and push alerts for the owner. OFF until configured; nothing is installed (no SDK needed).

Error tracker: OPERATOR_SENTRY_DSN (or SENTRY_DSN) = a Sentry-compatible DSN ("https://<public key>@<host>/<project id>"). Unhandled
errors (app._unhandled) are sent as one small event each to the DSN's store endpoint over HTTPS with the stdlib. The event carries the
exception type, a scrubbed one-line message, file:line:function frames (no local variables), the HTTP method and a path with ids
masked, the release (git sha) and environment. Never: request bodies, headers, cookies, query strings, user names, emails, prompts,
model output or secrets. The same error (type + place) is sent at most once per 10 minutes.

Alert sink: OPERATOR_ALERT_WEBHOOK (an https URL that takes a JSON POST, e.g. a Slack/Discord/Teams incoming webhook; the body has
both "text" and "content") and/or OPERATOR_ALERT_EMAIL (sent through the existing sign-up mail provider, OPERATOR_SIGNUP_MAIL=provider).
The leader process checks every OPERATOR_ALERT_EVERY_S seconds (default 300) for: 5xx rate, not ready (no workers / database),
disk under 2 GB, backup older than 26 h, restore drill older than 8 days, off-site backup older than 26 h (when configured),
AI spend cap reached, job queue depth. Each alert key is sent at most once per OPERATOR_ALERT_COOLDOWN_MIN (default 60) while it
lasts, plus one "cleared" line when it goes away. A failed deploy is Render's own notification (the new process never starts).

With nothing set, status() says "not configured" in plain words and nothing leaves the app."""
import hashlib, json, os, re, threading, time, traceback, uuid
from pathlib import Path
from urllib.parse import urlsplit

USER_AGENT = "operator-ops/1"
_LOCK = threading.Lock()
_SEEN = {}            # error fingerprint -> last sent (process memory)
ERR_DEDUPE_S = 600


# ---------------------------------------------------------------- scrubbing
_SCRUB = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"(?i)\b(bearer|basic|token|key|secret|password|passwd|pwd|api[_-]?key|authorization|cookie|session)\b(\s*[:=]\s*|\s+)\S+"), r"\1\2[redacted]"),
    (re.compile(r"\b(sk|pk|rk|whsec|xox[abp]|ghp|gho|AKIA|ASIA)[-_A-Za-z0-9]{8,}"), "[secret]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"), "[jwt]"),
    (re.compile(r"https?://\S+"), "[url]"),
    (re.compile(r"\+?\d[\d\s().-]{7,}\d"), "[number]"),
    (re.compile(r"\b[A-Za-z0-9_-]{32,}\b"), "[token]"),
]

def scrub(text, limit=300):
    s = str(text or "")
    for rx, rep in _SCRUB: s = rx.sub(rep, s)
    return s[:limit]

def scrub_path(path):
    """Keep the route shape, mask ids, slugs, tokens and anything that looks personal: /s/my-slug/register -> /s/:x/register."""
    segs = [s for s in str(path or "/").split("?")[0].split("/") if s]
    out = []
    for i, s in enumerate(segs[:8]):
        if i == 0 or (re.fullmatch(r"[a-z][a-z_-]{0,23}", s) and not (out and out[-1] in ("s", "d", "w", "p", "t", "mini"))): out.append(s)
        else: out.append(":x")
    return "/" + "/".join(out)


# ---------------------------------------------------------------- error tracker (Sentry-compatible store endpoint)
def dsn():
    v = (os.environ.get("OPERATOR_SENTRY_DSN") or os.environ.get("SENTRY_DSN") or "").strip()
    if not v: return None
    u = urlsplit(v)
    proj = u.path.rstrip("/").rsplit("/", 1)
    if u.scheme != "https" or not u.username or not u.hostname or len(proj) != 2 or not proj[1].isdigit(): return {"invalid": True}
    prefix = proj[0]
    host = u.hostname + (f":{u.port}" if u.port else "")
    return {"key": u.username, "store": f"https://{host}{prefix}/api/{proj[1]}/store/", "project": proj[1]}

def tracker_status():
    d = dsn()
    if d is None: return {"configured": False, "state": "not configured", "how": "set OPERATOR_SENTRY_DSN on Render"}
    if d.get("invalid"): return {"configured": False, "state": "OPERATOR_SENTRY_DSN is set but isn't a valid https DSN"}
    return {"configured": True, "state": "configured", "transport": "built-in HTTP reporter (no SDK)"}

def _release():
    try:
        from . import readiness
        return (readiness.candidate() or {}).get("sha")
    except Exception: return None

def build_event(exc, method="", path=""):
    tb = traceback.extract_tb(exc.__traceback__) if getattr(exc, "__traceback__", None) else []
    frames = [{"filename": os.path.basename(f.filename), "function": f.name, "lineno": f.lineno, "in_app": "operator_ai" in f.filename.replace("\\", "/")}
              for f in tb[-20:]]
    return {"event_id": uuid.uuid4().hex, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "platform": "python",
            "level": "error", "logger": "operator_ai", "server_name": "app", "release": _release(),
            "environment": (os.environ.get("OPERATOR_ENV") or ("render" if os.environ.get("RENDER") else "local")).strip().lower()[:32],
            "exception": {"values": [{"type": type(exc).__name__, "value": scrub(exc), "stacktrace": {"frames": frames}}]},
            "tags": {"method": str(method or "")[:8], "route": scrub_path(path)}}

def fingerprint(exc):
    tb = traceback.extract_tb(exc.__traceback__) if getattr(exc, "__traceback__", None) else []
    at = f"{os.path.basename(tb[-1].filename)}:{tb[-1].lineno}" if tb else ""
    return hashlib.sha256(f"{type(exc).__name__}|{at}".encode()).hexdigest()[:16]

def _http_post(url, body, headers, timeout=8):
    """The only network call in this module. Tests replace it (ops_alerts._transport)."""
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", "user-agent": USER_AGENT, **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r: return r.status

_transport = _http_post
def _spawn(fn): threading.Thread(target=fn, daemon=True, name="ops-alert").start()

_retry_until = 0.0
_rate_failures = 0


def _send_event(url, ev, auth, now):
    global _retry_until, _rate_failures
    from email.utils import parsedate_to_datetime
    with _LOCK:
        if now < _retry_until:
            return
    try:
        status = _transport(url, ev, {"x-sentry-auth": auth})
        retry = None
    except Exception as exc:
        status = getattr(exc, "code", None)
        retry = (getattr(exc, "headers", None) or {}).get("Retry-After")
    with _LOCK:
        if status == 429:
            _rate_failures = min(_rate_failures + 1, 8)
            delay = min(900, 5 * 2 ** _rate_failures)
            if retry:
                try:
                    delay = max(1, int(retry))
                except (ValueError, TypeError):
                    try:
                        delay = max(1, parsedate_to_datetime(retry).timestamp() - now)
                    except (ValueError, TypeError, OverflowError):
                        pass
            _retry_until = max(_retry_until, now + delay)
        elif status in (200, 201, 202, 204) and now >= _retry_until:
            _rate_failures = 0


def failure_event(stage, exc):
    """No input, exception text, headers, payload or account identifiers."""
    import logging
    reason = getattr(exc, "kind", None)
    allowed = ("auth", "permission", "binding", "invalid", "busy", "not_found", "timeout", "unknown", "provider")
    logging.getLogger("operator_ai.runtime").error(json.dumps({
        "event": "operation_failed", "stage": stage,
        "reason": reason if reason in allowed else "unspecified",
        "category": type(exc).__name__ if exc is not None else "failed"}))


def capture_exception(exc, method="", path="", now=None):
    """Send one scrubbed event for an unhandled error. Returns what happened; never raises into the request."""
    try:
        d = dsn()
        if not d or d.get("invalid"): return {"sent": False, "reason": "error tracker not configured"}
        fp, now = fingerprint(exc), now or time.time()
        with _LOCK:
            if now < _retry_until: return {"sent": False, "reason": "rate limited"}
            if now - _SEEN.get(fp, 0) < ERR_DEDUPE_S: return {"sent": False, "reason": "duplicate within 10 minutes"}
            _SEEN[fp] = now
        ev = build_event(exc, method, path)
        auth = f"Sentry sentry_version=7, sentry_client={USER_AGENT}, sentry_key={d['key']}"
        def go():
            _send_event(d["store"], ev, auth, now)
        _spawn(go)
        return {"sent": True, "event_id": ev["event_id"]}
    except Exception as e:
        print("error tracker:", type(e).__name__); return {"sent": False, "reason": type(e).__name__}


# ---------------------------------------------------------------- alert sink
def _webhook():
    v = (os.environ.get("OPERATOR_ALERT_WEBHOOK") or "").strip()
    return v if v.startswith("https://") else ""

def _email():
    v = (os.environ.get("OPERATOR_ALERT_EMAIL") or "").strip()
    return v if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v) else ""

def sink_status():
    ch = []
    if _webhook(): ch.append("webhook")
    if _email():
        try:
            from . import signup_mail
            ok = signup_mail.transport() == "provider" and signup_mail.provider_status()["configured"]
        except Exception: ok = False
        ch.append("email" if ok else "email (mail provider not set up: OPERATOR_SIGNUP_MAIL=provider + its settings)")
    if (os.environ.get("OPERATOR_ALERT_WEBHOOK") or "").strip() and not _webhook(): ch.append("OPERATOR_ALERT_WEBHOOK ignored: it must start with https://")
    return {"configured": any(c in ("webhook", "email") for c in ch), "channels": ch,
            "state": "configured" if any(c in ("webhook", "email") for c in ch) else "not configured: alerts show only on the owner command centre"}

def status():
    return {"error_tracker": tracker_status(), "alerts": sink_status()}

def _state_file():
    from . import config
    d = Path(config.DATA_DIR) / "run"; d.mkdir(parents=True, exist_ok=True); return d / "ops_alerts.json"

def _load():
    try: return json.loads(_state_file().read_text())
    except Exception: return {}

def _save(s):
    try: _state_file().write_text(json.dumps(s, indent=1))
    except OSError: pass

def _cooldown_s():
    try: return max(5, int(os.environ.get("OPERATOR_ALERT_COOLDOWN_MIN") or 60)) * 60
    except ValueError: return 3600

def _deliver(text):
    from . import config
    line = f"[{config.BRAND}] {scrub(text, 500)}"
    sent = []
    if _webhook():
        try: _transport(_webhook(), {"text": line, "content": line}, {}); sent.append("webhook")
        except Exception as e: print("alert webhook failed:", type(e).__name__)
    if _email():
        try:
            from . import signup_mail
            if signup_mail.transport() == "provider" and signup_mail.provider_status()["configured"]:
                st = signup_mail.provider_status()
                msg = {"subject": line[:120], "from_name": config.BRAND, "text": line + "\n\nOpen the owner command centre for details."}
                r = (signup_mail._send_sendgrid if st["provider"] == "sendgrid" else signup_mail._send_smtp)(_email(), msg)
                if r.get("accepted"): sent.append("email")
        except Exception as e: print("alert email failed:", type(e).__name__)
    return sent

def alert(key, text, now=None):
    """Send one alert for `key` unless the same key was sent within the cooldown. Returns {"sent": [...], "skipped": reason|None}."""
    if not sink_status()["configured"]: return {"sent": [], "skipped": "not configured"}
    now = now or time.time()
    with _LOCK:
        s = _load(); last = (s.get(key) or {}).get("at", 0)
        if (s.get(key) or {}).get("active") and now - last < _cooldown_s(): return {"sent": [], "skipped": "duplicate (cooldown)"}
        s[key] = {"at": now, "active": True, "text": scrub(text, 200)}; _save(s)
    return {"sent": _deliver(text), "skipped": None}

def clear(key, now=None):
    """The condition went away: one 'cleared' line, then the key can alert again."""
    with _LOCK:
        s = _load()
        if not (s.get(key) or {}).get("active"): return False
        s[key] = {"at": now or time.time(), "active": False}; _save(s)
    if sink_status()["configured"]: _deliver(f"Cleared: {key}")
    return True


# ---------------------------------------------------------------- P2-9/P2-14: non-fatal failures on money and delivery paths
REPORTED = []         # the last few reports in this process (owner diagnostics and tests); never holds personal data
_REPORT_KEEP = 50

def report(where, exc=None, note=""):
    """A step on a money, ledger, delivery or approval path failed but must not break the caller (it used to be `except: pass`).
    Logs one scrubbed line, sends the exception to the error tracker (deduped per type+place) and raises an owner alert keyed by
    `where` (cooldown per key; nothing leaves the app when no alert sink is set). Never raises."""
    try:
        what = type(exc).__name__ if exc is not None else "failed"
        line = f"ops: {str(where)[:80]} {what}" + (f": {scrub(note, 160)}" if note else "")
        print(line)
        with _LOCK:
            REPORTED.append({"at": time.time(), "where": str(where)[:80], "error": what, "note": scrub(note, 160)})
            del REPORTED[:-_REPORT_KEEP]
        if exc is not None: capture_exception(exc, path=f"/internal/{str(where)[:40]}")
        alert(f"op:{str(where)[:60]}", f"Background step failed ({where}): {what}. The action itself went ahead; check the logs.")
        return True
    except Exception as e:
        try: print("ops report failed:", type(e).__name__)
        except Exception: pass
        return False


# ---------------------------------------------------------------- conditions
ALERT_KEYS = ("errors", "workers", "disk", "backup", "drill", "offsite", "ai_cap", "queue", "db")

def conditions(sysm=None, now=None):
    """{key: text} for every alert condition that holds now. Reads only."""
    from . import metrics
    now = now or time.time(); sysm = sysm or {}; out = {}
    try:
        sy = metrics.system(sysm)
        for a in sy.get("alerts") or []:
            k = a.get("key")
            if k in ("errors", "workers", "disk", "queue"): out.setdefault(k, a.get("text") or k)
            elif k == "backup" and "hours old" in (a.get("text") or ""): out.setdefault("backup", a["text"])
    except Exception as e: out["db"] = f"Health check failed to run ({type(e).__name__})."
    try:
        from . import upkeep
        stale = upkeep.stale_alert(now, notify=False)
        if stale: out["drill"] = "; ".join(stale)
    except Exception: pass
    try:
        from . import offsite_backup
        a = offsite_backup.age_alert(now)
        if a: out["offsite"] = a
    except Exception: pass
    try:
        b = metrics._budget()
        if (b.get("thresholds") or {}).get("100"): out["ai_cap"] = "The AI spend cap is reached: AI features are paused until the cap is raised."
    except Exception: pass
    return out

def check(sysm=None, now=None):
    """Alert on every condition that holds, clear the ones that went away. Returns {"alerted": [...], "cleared": [...]}."""
    now = now or time.time(); cur = conditions(sysm, now); res = {"alerted": [], "cleared": []}
    for k, text in cur.items():
        if alert(k, text, now)["sent"]: res["alerted"].append(k)
    for k, v in _load().items():
        if v.get("active") and k not in cur and clear(k, now): res["cleared"].append(k)
    return res

def start(sysm_fn=None):
    """Leader-only loop (app._background). Does nothing unless an alert sink is configured."""
    if not sink_status()["configured"]: return False
    every = max(60, int(os.environ.get("OPERATOR_ALERT_EVERY_S") or 300))
    from . import shutdown
    def loop():
        if shutdown.wait(min(120, every)): return   # the app is shutting down: no alert is pushed from here
        while True:
            try: check(sysm_fn() if sysm_fn else None)
            except Exception as e: print("ops alerts:", type(e).__name__)
            if shutdown.wait(every): return
    threading.Thread(target=loop, daemon=True, name="ops-alerts").start(); return True
