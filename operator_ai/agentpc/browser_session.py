"""Package 39: the member's own embedded browser with human takeover and hand-back.

One supervised, interactive browser per member, shown beside the chat. The agent drives it through an authorised task plan; when a
site asks for a password, a one-time code, a CAPTCHA or a 2-step prompt, the session moves to `login_required`, the member gets an
in-app notification, presses "Take control", does the human part themselves, and presses "Hand back". The agent then resumes the
SAME task from the CURRENT page (its step cursor is kept; nothing is replayed from the start), after re-checking that the task,
the workspace connection generation and the member's approval are still the ones the task started with.

Guarantees (each is tested in tests/test_browser_handoff.py):
- Exactly one controlling party at a time (agent | student | nobody). The student holds a lease token (only its sha256 is kept); every
  input, frame and hand-back carries it; a reconnect rotates it (the old tab loses control); a lease that is not renewed in
  LEASE_S moves the session to `paused`, never to the agent (no agent takeover of a half-typed login).
- The agent never types into password / OTP / card / CAPTCHA fields, never solves a CAPTCHA and never reads field values: its
  observation is the page's visible text (input values are not part of it) and a field list without values.
- Agent-visible screenshots are masked (Playwright mask=) over every sensitive input and CAPTCHA widget. Student-control frames are
  rendered in memory for that student only and are never written to disk or to the agent's artifacts. Student keystrokes are never
  logged: the input log keeps the event kind only.
- Per member + tenant: its own persistent profile dir (logins survive between sessions), its own browser process and context, and a
  per-session artifacts dir, all under the workspace's data dir. Member B can't see, drive or hand back member A's session.
- Every navigation and sub-request goes through browser_service.guard_url (SSRF guard: public http(s) only). Downloads, native
  desktop apps, browser-internal pages and CAPTCHA/anti-bot bypass are unsupported and reported as such (capabilities()).

Lifecycle (addendum section 9; every state is persisted with its history in the workspace database, table browser_sessions /
browser_session_history): created -> starting -> running; running <-> permission_required (a step marked confirm=True waits for the
member's explicit go-ahead for THAT step on THAT site), login_required, student_control, handback_pending, resumed, paused;
student_control -> disconnected (the student's lease lapsed: nobody controls, the agent never takes over) -> reconnecting (the runtime
is checked before a new lease is issued) -> student_control, or -> paused after DISCONNECT_GRACE_S; terminal: completed, canceled,
expired, failed; a terminal session may become retained_for_review only by the member's explicit choice (with an end date and a
deletion path). A VIEWER leaving is not a state change: permitted background work continues without an open pane.

Limits stated honestly: the live browser/desktop lives in the process that started it (the registry is in memory). With several web
processes, each sets OPERATOR_WORKER_URL to its own internal address and api_browser forwards a request to the process that owns the
session; an owner that can't be reached gets an honest 503, never a false 404 or a second session (not yet run on a real multi-process host). A server restart cannot keep a live runtime: on the next lookup the durable record of
an orphaned session is moved to `failed` (reason runtime_lost_restart) and an action that was in flight is reported as outcome
unknown; it is never claimed to be running and nothing is replayed. Progress for chat goes to operator_ai/task_events.py."""
from __future__ import annotations
import concurrent.futures, contextvars, hashlib, hmac, json, os, queue, re, secrets, subprocess, threading, time, urllib.parse
from pathlib import Path

STATES = ("created", "starting", "running", "permission_required", "login_required", "paused", "student_control", "handback_pending", "resumed",
          "disconnected", "reconnecting", "canceled", "expired", "failed", "completed", "retained_for_review")
TERMINAL = frozenset({"completed", "canceled", "expired", "failed", "retained_for_review"})
_ENDS = {"completed", "canceled", "expired", "failed"}
TRANSITIONS = {
    "created": {"starting", "canceled", "failed"},
    "starting": {"running", "canceled", "failed"},
    "running": {"permission_required", "login_required", "paused", "student_control", "completed", "canceled", "expired", "failed"},
    "permission_required": {"resumed", "student_control", "paused", "canceled", "expired", "failed"},
    "login_required": {"student_control", "paused", "canceled", "expired", "failed"},
    "student_control": {"handback_pending", "disconnected", "paused", "canceled", "expired", "failed"},
    "disconnected": {"reconnecting", "paused", "canceled", "expired", "failed"},
    "reconnecting": {"student_control", "paused", "canceled", "expired", "failed"},
    "handback_pending": {"resumed", "paused", "canceled", "expired", "failed"},
    "resumed": {"running", "permission_required", "login_required", "student_control", "paused", "completed", "canceled", "expired", "failed"},
    "paused": {"student_control", "handback_pending", "canceled", "expired", "failed"},
    "completed": {"retained_for_review"}, "canceled": {"retained_for_review"}, "expired": {"retained_for_review"}, "failed": {"retained_for_review"},
    "retained_for_review": {"expired"},
}
CONTROLLER = {"running": "agent", "resumed": "agent", "student_control": "student"}   # every other state: nobody controls
AGENT_STATES = ("running", "resumed")
TAKE_FROM = ("running", "resumed", "login_required", "paused", "permission_required")
WAITING_STATES = ("permission_required", "login_required")

LEASE_S = float(os.environ.get("OPERATOR_BROWSER_LEASE_S", "45"))
SESSION_TTL_S = float(os.environ.get("OPERATOR_BROWSER_SESSION_TTL_S", "1800"))
HANDOFF_WAIT_S = float(os.environ.get("OPERATOR_BROWSER_HANDOFF_WAIT_S", "900"))
APPROVAL_TTL_S = float(os.environ.get("OPERATOR_BROWSER_APPROVAL_TTL_S", "3600"))
DISCONNECT_GRACE_S = float(os.environ.get("OPERATOR_BROWSER_DISCONNECT_GRACE_S", "120"))
ARTIFACT_TTL_S = float(os.environ.get("OPERATOR_BROWSER_ARTIFACT_TTL_S", "86400"))   # masked shots of an ended session: deleted after this
RETAIN_MAX_DAYS = 30
ORPHAN_S = float(os.environ.get("OPERATOR_BROWSER_ORPHAN_S", "30"))   # a non-terminal record with no heartbeat for this long, from another boot
HB_EVERY_S = 10.0
START_MAX_S = float(os.environ.get("OPERATOR_BROWSER_START_MAX_S", "150"))   # t997u: a session still 'starting' after this never got its browser
AGENT_IDLE_S = float(os.environ.get("OPERATOR_BROWSER_AGENT_IDLE_S", "90"))   # t997u: 'running' with nobody driving it for this long is ended, not left holding a browser
BOOT = secrets.token_hex(8)   # this process; a durable record from another boot can't have a live runtime here
WORKER_URL = os.environ.get("OPERATOR_WORKER_URL", "").strip().rstrip("/")   # this process's own internal address, when several web processes run
VIEWPORT = (1280, 800)
MAX_STEPS = 60
MAX_TYPE = 500

# CSS for every field the agent must never type into or see, and that agent screenshots mask. Over-matching is the safe direction.
SENSITIVE_CSS = ", ".join((
    "input[type='password']", "input[autocomplete*='password' i]", "input[autocomplete='one-time-code' i]", "input[autocomplete^='cc-' i]",
    "input[name*='pass' i]", "input[id*='pass' i]", "input[name*='otp' i]", "input[id*='otp' i]", "input[name*='totp' i]", "input[name*='mfa' i]",
    "input[name*='2fa' i]", "input[id*='2fa' i]", "input[name*='verification' i]", "input[id*='verification' i]", "input[name*='passcode' i]",
    "input[name*='cvv' i]", "input[name*='cvc' i]", "input[name*='cardnumber' i]", "input[name*='card_number' i]", "input[name='pin' i]", "input[name*='ssn' i]",
    "[data-sensitive]", ".g-recaptcha", ".h-captcha", ".cf-turnstile", "[data-sitekey]", "iframe[src*='recaptcha']", "iframe[src*='hcaptcha']",
    "iframe[src*='turnstile']", "iframe[src*='challenges']", "iframe[src*='arkoselabs']", "iframe[src*='funcaptcha']", "[class*='captcha' i]", "[id*='captcha' i]"))

_DETECT_JS = r"""(css) => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const kinds = new Set();
  for (const i of Array.from(document.querySelectorAll('input')).filter(vis)) {
    const t = (i.type || '').toLowerCase(), ac = (i.getAttribute('autocomplete') || '').toLowerCase();
    const nm = [i.name, i.id, i.getAttribute('aria-label'), i.placeholder].join(' ').toLowerCase();
    if (t === 'password' || ac.includes('password') || /passw/.test(nm)) kinds.add('password');
    if (ac === 'one-time-code' || /(^|[^a-z])(otp|totp|2fa|mfa|one.?time|verification.?code|security.?code|auth(entication)?.?code|passcode)([^a-z]|$)/.test(nm)) kinds.add('otp');
  }
  if (document.querySelector('.g-recaptcha, .h-captcha, .cf-turnstile, [data-sitekey], iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"], iframe[src*="challenges"], iframe[src*="arkoselabs"], iframe[src*="funcaptcha"], iframe[title*="captcha" i], [class*="captcha" i], [id*="captcha" i]')) kinds.add('captcha');
  const txt = ((document.body && document.body.innerText) || '').slice(0, 6000);
  if (/verify you are human|are you a robot|i'm not a robot|unusual traffic|press and hold/i.test(txt)) kinds.add('captcha');
  if (/two-factor|2-step verification|two-step verification|enter the code (we|that we) sent|verify it'?s you|authenticator app|use your security key|approve (the )?sign-?in/i.test(txt)) kinds.add('two_factor');
  return Array.from(kinds).sort();
}"""

_FIELDS_JS = r"""(css) => Array.from(document.querySelectorAll('input, textarea, select')).slice(0, 80).map((el) => {
  const lab = (el.labels && el.labels[0] && el.labels[0].innerText) || el.getAttribute('aria-label') || el.placeholder || '';
  return {name: (el.name || el.id || '').slice(0, 60), type: (el.type || el.tagName || '').toLowerCase().slice(0, 20), label: lab.trim().slice(0, 80),
          sensitive: el.matches(css) || !!el.closest('[data-sensitive]')};
})"""

# launch-push: what a planner may act on. Every visible field and clickable gets data-mbx="N" so a step can name it exactly; field VALUES
# of sensitive fields (passwords, codes, card numbers) are never returned (only whether they are filled), and the agent can't fill them;
# an ordinary field shows its first 60 characters so the planner can see what it already typed.
_CONTROLS_JS = r"""(css) => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none'; };
  const out = []; let n = 0;
  for (const el of document.querySelectorAll('input, textarea, select, button, a[href], [role=button], [role=link], input[type=submit]')) {
    if (out.length >= 120) break;
    if (!vis(el) || el.disabled) continue;
    const tag = el.tagName.toLowerCase(); const type = (el.type || '').toLowerCase();
    if (tag === 'input' && type === 'hidden') continue;
    el.setAttribute('data-mbx', String(++n));
    const lab = (el.labels && el.labels[0] && el.labels[0].innerText) || el.getAttribute('aria-label') || el.placeholder || el.innerText || el.value && (type === 'submit' || type === 'button') && el.value || el.title || '';
    const field = tag === 'textarea' || tag === 'select' || (tag === 'input' && !['submit', 'button', 'image', 'reset'].includes(type));
    const sens = el.matches(css) || !!el.closest('[data-sensitive]');
    out.push({ref: n, kind: field ? 'field' : 'click', tag, type: type.slice(0, 20), name: (el.name || el.id || '').slice(0, 60),
              label: String(lab).replace(/\s+/g, ' ').trim().slice(0, 80), href: tag === 'a' ? (el.getAttribute('href') || '').slice(0, 200) : '',
              submit: tag === 'button' ? (type === 'submit' || (!el.getAttribute('type') && !!el.form)) : type === 'submit',
              sensitive: sens, filled: field ? String(el.value || '').length > 0 : false,
              value: field && !sens && !['checkbox', 'radio'].includes(type) ? String(el.value || '').slice(0, 60) : (type === 'checkbox' || type === 'radio') ? (el.checked ? 'checked' : '') : ''});
  }
  return out;
}"""

_SENSITIVE_EL_JS = "(el, css) => el.matches(css) || !!el.closest('[data-sensitive]') || el.closest('iframe') !== null"
_FOCUS_SENSITIVE_JS = "(css) => { const el = document.activeElement; return !!el && el !== document.body && (el.matches(css) || !!el.closest('[data-sensitive]') || el.tagName === 'IFRAME'); }"

KEYS_OK = re.compile(r"^(?:Enter|Tab|Shift\+Tab|Backspace|Delete|Escape|ArrowUp|ArrowDown|ArrowLeft|ArrowRight|Home|End|PageUp|PageDown|Space|"
                     r"Control\+a|Control\+A|Meta\+a|.)$")
BLOCKED_SCHEMES = ("file", "chrome", "edge", "about", "javascript", "view-source", "devtools", "chrome-extension", "data", "blob", "ftp", "ws", "wss")


class BrowserError(Exception):
    """A refused or failed browser operation. code is stable (tests and routes use it); status is the HTTP status the route returns."""
    def __init__(self, code, msg, status=409):
        super().__init__(msg); self.code, self.msg, self.status = code, msg, status


class DriverUnavailable(BrowserError):
    def __init__(self, msg): super().__init__("browser_unavailable", msg, 503)


# ------------------------------------------------------------------ where things live (per tenant, per member, per session)
def member_key(tenant, username):
    from . import sandbox as sb
    return sb.member_key(tenant, username)

def root_dir() -> Path:
    from .. import agent_memory
    return agent_memory.scope_dir("member_browser")

def profile_dir(root: Path, mkey: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{16,64}", mkey or ""): raise BrowserError("bad_member", "bad member key", 400)
    p = root / "profiles" / mkey
    p.mkdir(parents=True, exist_ok=True)
    try: os.chmod(p, 0o700)
    except OSError: pass
    _write_private_prefs(p)
    return p

def _write_private_prefs(p: Path):
    """The member's profile keeps cookies (so a login survives), never saved passwords or autofill entries."""
    d = p / "Default"; d.mkdir(exist_ok=True)
    f = d / "Preferences"
    try: cur = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception: cur = {}
    cur["credentials_enable_service"] = False; cur["credentials_enable_autosignin"] = False
    cur.setdefault("profile", {})["password_manager_enabled"] = False
    a = cur.setdefault("autofill", {}); a["profile_enabled"] = False; a["credit_card_enabled"] = False; a["enabled"] = False
    cur.setdefault("download", {})["prompt_for_download"] = False
    cur.setdefault("session", {})["restore_on_startup"] = 5
    f.write_text(json.dumps(cur), encoding="utf-8")
    _no_session_restore(p)

SESSION_FILES = ("Current Session", "Current Tabs", "Last Session", "Last Tabs")
def _no_session_restore(p: Path):
    """Session-restore snapshots save the text of open form fields (a revealed password is a text field). The profile keeps none:
    old snapshots are deleted and Default/Sessions is a plain file, so the browser can't create the snapshot folder at all."""
    import shutil
    d = p / "Default"
    for n in SESSION_FILES:
        try: (d / n).unlink()
        except OSError: pass
    s = d / "Sessions"
    if s.is_dir() and not s.is_symlink(): shutil.rmtree(s, ignore_errors=True)
    if not s.exists(): s.write_bytes(b"")

def _safe_url_for_log(url):
    """scheme://host/path only: a query string or fragment can carry a magic-link token or a code."""
    try:
        u = urllib.parse.urlsplit(url or ""); return f"{u.scheme}://{u.netloc}{u.path}"[:300]
    except Exception: return ""

def guard(url):
    """Member-browser URL policy: browser_service's SSRF guard (public http(s) only) plus no browser-internal or local schemes."""
    from .. import browser_service as bs
    raw = (url or "").strip()
    sch = urllib.parse.urlsplit(raw).scheme.lower()
    if sch in BLOCKED_SCHEMES or sch not in ("http", "https"): raise BrowserError("blocked_url", "Only public web pages (http or https) open in the member browser.", 400)
    try: bs.guard_url(raw)
    except bs.BrowseError as e: raise BrowserError("blocked_url", str(e), 400)
    return raw


# ------------------------------------------------------------------ launch-push (3 Dec 2026, Junior t888u): capacity, memory guard, sealed cookies
# The web service shares a 2 GB box with every member browser (one headless Chrome is ~0.3-0.4 GB). At most MAX_LIVE run at once and a
# new one only starts when the box has MIN_FREE_MB left, so a burst of web tasks queues instead of taking the site down.
SHOT_TIMEOUT_MS = int(os.environ.get("OPERATOR_BROWSER_SHOT_TIMEOUT_MS", "12000"))
SEARCHY = re.compile(r"search|query|\bfind\b|\bgo\b|look ?up", re.I)
CONTROL_TIMEOUT_MS = int(os.environ.get("OPERATOR_BROWSER_CONTROL_TIMEOUT_MS", "10000"))
MAX_LIVE = int(os.environ.get("OPERATOR_BROWSER_MAX_LIVE", "4"))   # t945u: box-wide now (both web processes); the live box is 2 CPU / 4 GB (Render 2c-4g): ~1.3 GB app + ~0.3 GB per browser, and MIN_FREE_MB still guards
MIN_FREE_MB = int(os.environ.get("OPERATOR_BROWSER_MIN_FREE_MB", "450"))


def _reclaimable(stat_path, key):
    """Bytes of inactive file cache the kernel drops before it would OOM (cgroup memory.stat). t909u: the container's usage counter
    includes page cache (reading the 1.6 GB knowledge store fills it), so without this a box with plenty of real memory said 'low memory'
    and every web task sat in the queue. Same working-set rule the host platform uses: usage - inactive_file."""
    try:
        for line in open(stat_path):
            k, _, v = line.partition(" ")
            if k == key: return int(v.strip())
    except (OSError, ValueError): pass
    return 0


def free_mb():
    """Memory this process may still use, in MB: the container limit (cgroup v2 / v1) minus its working set when there is one, else MemAvailable."""
    for lim, cur, stat, key in (("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.stat", "inactive_file"),
                                ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes",
                                 "/sys/fs/cgroup/memory/memory.stat", "total_inactive_file")):
        try:
            l = open(lim).read().strip(); c = int(open(cur).read().strip())
            if l != "max" and int(l) < (1 << 50):
                ws = max(0, c - _reclaimable(stat, key))
                return max(0, (int(l) - ws) // (1 << 20))
        except (OSError, ValueError): pass
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"): return int(line.split()[1]) // 1024
    except (OSError, ValueError): pass
    return 1 << 20   # unknown platform (e.g. Windows dev box): don't block


def live_count(manager=None):
    m = manager or MANAGER
    return sum(1 for x in m.all() if x.runtime == "browser" and x.driver is not None and x.state not in TERMINAL)


# t945u: the live server runs two web processes on one box. MAX_LIVE is a box-wide cap, so each process publishes how many browsers it
# holds (DATA_DIR/run/browsers/<boot>.json, refreshed by the reaper every few seconds) and capacity() adds the other processes' fresh counts.
PEER_FRESH_S = 30.0


import contextlib as _ctxlib


@_ctxlib.contextmanager
def _member_lock(mkey):
    """t945u: live, two chat tasks sent at the same moment started two browsers for one member (one in each web process). One start at a
    time per member, box-wide: an flock on the shared disk, held until the new session's row (with its heartbeat) is written."""
    f = None
    try:
        import fcntl
        f = open(_peer_dir() / f"m-{hashlib.sha256(str(mkey).encode()).hexdigest()[:24]}.lock", "a+")
        fcntl.flock(f, fcntl.LOCK_EX)
    except Exception:
        f = None
    try: yield
    finally:
        if f is not None:
            try:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_UN)
            finally: f.close()


def _peer_dir():
    from .. import config
    d = config.DATA_DIR / "run" / "browsers"; d.mkdir(parents=True, exist_ok=True); return d


def publish_live(manager=None):
    try:
        p = _peer_dir() / f"{BOOT}.json"; tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"live": live_count(manager), "at": time.time(), "pid": os.getpid()})); os.replace(tmp, p)
    except Exception: pass


def peer_live(now=None) -> int:
    """Browsers held by the OTHER web processes on this box (fresh reports only; a dead process's file goes stale and is ignored)."""
    now = now or time.time(); n = 0
    try:
        for f in _peer_dir().glob("*.json"):
            if f.stem == BOOT: continue
            try:
                j = json.loads(f.read_text())
                if now - float(j.get("at") or 0) <= PEER_FRESH_S: n += int(j.get("live") or 0)
                elif now - float(j.get("at") or 0) > 3600: f.unlink()
            except (OSError, ValueError): continue
    except Exception: pass
    return n


def capacity(manager=None) -> dict:
    """{ok, live, max, free_mb, why}: may one more member browser start right now? (box-wide: this process + the other web processes)"""
    live, fm = live_count(manager) + peer_live(), free_mb()
    if live >= MAX_LIVE: return {"ok": False, "live": live, "max": MAX_LIVE, "free_mb": fm, "why": "at_capacity"}
    if fm < MIN_FREE_MB: return {"ok": False, "live": live, "max": MAX_LIVE, "free_mb": fm, "why": "low_memory"}
    return {"ok": True, "live": live, "max": MAX_LIVE, "free_mb": fm, "why": ""}


# Cookies: a login survives between tasks, but never as plain text on disk. When a browser closes, its cookies are sealed
# (AES-GCM, key in DATA_DIR/run/browser_jar.key, 0600, per box) into the member's own profile as cookies.jar, and Chrome's own cookie
# database is deleted. The next session for the same member unseals them into the new browser. Deleting the key = every member
# simply signs in again. Passwords and codes are never in the jar (the member typed them into the site; the agent never sees them).
JAR = "cookies.jar"
_PLAIN_COOKIE_FILES = ("Default/Cookies", "Default/Cookies-journal", "Default/Network/Cookies", "Default/Network/Cookies-journal")


def _jar_key() -> bytes:
    from .. import config
    f = config.DATA_DIR / "run" / "browser_jar.key"
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        try:
            fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try: os.write(fd, secrets.token_bytes(32))
            finally: os.close(fd)
        except FileExistsError: pass
    k = f.read_bytes()
    if len(k) < 32: raise BrowserError("jar_key", "cookie key unreadable", 500)
    return k[:32]


def seal_cookies(profile: Path, cookies: list, mkey: str = ""):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    ct = AESGCM(_jar_key()).encrypt(nonce, json.dumps(cookies or []).encode(), ("jar|" + str(mkey or Path(profile).name)).encode())
    tmp = Path(profile) / (JAR + ".tmp"); tmp.write_bytes(b"MBJ1" + nonce + ct)
    try: os.chmod(tmp, 0o600)
    except OSError: pass
    os.replace(tmp, Path(profile) / JAR)


def unseal_cookies(profile: Path, mkey: str = "") -> list:
    f = Path(profile) / JAR
    if not f.exists(): return []
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        b = f.read_bytes()
        if b[:4] != b"MBJ1": return []
        return json.loads(AESGCM(_jar_key()).decrypt(b[4:16], b[16:], ("jar|" + str(mkey or Path(profile).name)).encode()))
    except Exception:
        return []   # wrong key / tampered: the member signs in again; never a crash


def _site_of(domain: str) -> str:
    d = (domain or "").lstrip(".").lower()
    parts = d.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "org", "ac", "gov", "com", "net") and len(parts[-1]) == 2: return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else d


def remembered_sites(profile: Path, mkey: str = "", now=None) -> list:
    """t946u: the sites this member's browser keeps a sign-in (cookies) for, newest expiry first. Names and dates only: never a cookie
    value. A site is listed while it has a cookie that hasn't expired; the site itself decides when the sign-in really ends."""
    now = now or time.time(); by = {}
    for c in unseal_cookies(profile, mkey):
        exp = float(c.get("expires") or -1)
        if 0 < exp < now: continue
        site = _site_of(str(c.get("domain") or ""))
        if not site: continue
        r = by.setdefault(site, {"site": site, "cookies": 0, "until": None, "session_only": False})
        r["cookies"] += 1
        if exp <= 0: r["session_only"] = True
        elif r["until"] is None or exp > r["until"]: r["until"] = exp
    mine = _signed_in(profile)
    for r in by.values(): r["signed_in"] = r["site"] in mine   # True: the member signed in here; False: cookies a site saved while a task read it
    return sorted(by.values(), key=lambda r: (not r["signed_in"], r["site"]))


SIGNED_IN = "signed_in.json"


def _signed_in(profile: Path) -> dict:
    try: return json.loads((Path(profile) / SIGNED_IN).read_text()) or {}
    except Exception: return {}


def mark_signed_in(profile: Path, host: str):
    """t946u: the member signed in to this site themselves in the pane (names and dates only)."""
    site = _site_of(host or "")
    if not site or not profile: return
    d = _signed_in(profile); d[site] = time.time()
    try: (Path(profile) / SIGNED_IN).write_text(json.dumps(d))
    except OSError: pass


def forget_site(profile: Path, site: str, mkey: str = "") -> int:
    """Sign the member out of one site in their browser: its cookies leave the sealed jar. -> how many were removed."""
    site = _site_of(site or "")
    if not site: return 0
    jar = unseal_cookies(profile, mkey)
    keep = [c for c in jar if _site_of(str(c.get("domain") or "")) != site]
    if len(keep) != len(jar): seal_cookies(profile, keep, mkey)
    d = _signed_in(profile)
    if d.pop(site, None) is not None:
        try: (Path(profile) / SIGNED_IN).write_text(json.dumps(d))
        except OSError: pass
    return len(jar) - len(keep)


def wipe_plain_cookies(profile: Path):
    for rel in _PLAIN_COOKIE_FILES:
        try: (Path(profile) / rel).unlink()
        except OSError: pass


# ------------------------------------------------------------------ the real browser (Edge / Chrome via Playwright, one thread per session)
def _channels():
    env = os.environ.get("OPERATOR_MEMBER_BROWSER_CHANNELS")
    if env: return [c.strip() for c in env.split(",") if c.strip()]
    return ["msedge", "chrome"] if os.name == "nt" else ["chrome", "msedge", "chromium"]

class PlaywrightDriver:
    """Owns one Playwright instance + one persistent browser context on its own thread (Playwright's sync API is thread-bound).
    Every call is a function run on that thread. The context: the member's own persistent profile, downloads refused, service
    workers blocked, every request SSRF-guarded (redirect hops included), popups folded back into the one visible tab."""
    def __init__(self, profile: Path, viewport=VIEWPORT, start_timeout=60):
        self.profile, self.viewport = Path(profile), viewport
        self._q: queue.Queue = queue.Queue(); self._ready = threading.Event(); self._err = None; self.page = None; self.ctx = None
        self.channel = None; self.blocked: list[str] = []; self.errors: list[str] = []; self.closed = False; self.dead = False
        self.tag = "opai-member=" + secrets.token_hex(8)   # on Chrome's command line, so THIS browser can be killed if it won't close
        self._th = threading.Thread(target=self._loop, name="member-browser", daemon=True); self._th.start()
        if not self._ready.wait(start_timeout):
            # Slot leak (t997u): the launch thread used to carry on after this timeout, so a late Chrome stayed open with no session
            # holding it (uncounted, ~300 MB each) until the next deploy, and the memory guard then queued every later task as "busy".
            self.closed = True; self._q.put(None); self._kill()
            raise DriverUnavailable("The browser didn't start in time.")
        if self._err: raise DriverUnavailable(self._err)

    def _kill(self):
        """Last resort for a browser that didn't start in time or won't close: kill this driver's own Chrome (matched by its tag)."""
        if os.name == "nt": return   # no pkill; no member browser runs on a Windows dev box
        try: subprocess.run(["pkill", "-9", "-f", self.tag], timeout=10, capture_output=True)
        except Exception: pass

    def _launch(self, pw):
        errs = []
        from .. import pin_proxy   # N-3: Chrome AND route.fetch go through the pin proxy; no second lookup of a checked name
        args = ["--disable-extensions", "--no-first-run", "--disable-sync", "--mute-audio", "--disable-background-networking",
                "--disable-dev-shm-usage", "--renderer-process-limit=2",   # launch-push: small /dev/shm on the host; fewer renderers on 2 GB
                "--disable-features=PasswordManagerOnboarding,AutofillServerCommunication,Translate", "--password-store=basic", *pin_proxy.hardening_args(), *(["--" + self.tag] if getattr(self, "tag", "") else [])]
        for ch in _channels():
            try:
                kw = dict(headless=True, viewport={"width": self.viewport[0], "height": self.viewport[1]}, accept_downloads=False,
                          service_workers="block", permissions=[], args=args, proxy=pin_proxy.playwright_proxy())
                if ch.startswith("/") or ch.endswith(".exe"): kw["executable_path"] = ch
                elif ch != "chromium": kw["channel"] = ch
                ctx = pw.chromium.launch_persistent_context(str(self.profile), **kw)
                self.channel = ch; return ctx
            except Exception as e:
                errs.append(f"{ch}: {str(e).splitlines()[0][:160]}")
        raise RuntimeError("no browser could be launched (" + "; ".join(errs) + ")")

    def _loop(self):
        pw = None
        try:
            from playwright.sync_api import sync_playwright
            pw = sync_playwright().start()
            self.ctx = self._launch(pw)
            self.ctx.set_default_timeout(20000)
            self.ctx.route("**/*", self._route)
            self.ctx.on("page", self._on_page)
            self.ctx.on("close", lambda *_: setattr(self, "dead", True))   # the browser process went away under us
            try:
                jar = unseal_cookies(self.profile)
                if jar: self.ctx.add_cookies(jar)
            except Exception: pass
            self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
            for extra in self.ctx.pages[1:]:
                try: extra.close()
                except Exception: pass
        except Exception as e:
            # 14 Dec real-user round: the launcher's own error ("BrowserType.launch_persistent_context: Chromium distribution 'msedge' is not found at
            # undefined\\Program Files...") was shown to the member word for word. The detail goes to the server log; the member gets a plain line.
            import logging; logging.getLogger(__name__).error("member browser failed to start: %s", str(e).splitlines()[0][:300] if str(e) else type(e).__name__)
            self._err = "The browser couldn't start on our side. That's ours to fix, not something you did; try again in a few minutes."
            self._ready.set()
            try: pw and pw.stop()
            except Exception: pass
            return
        self._ready.set()
        while True:
            # Playwright's sync API only processes browser events (route handlers, popups, navigations a click started) while a
            # Playwright call is running on this thread, so an idle driver keeps pumping instead of blocking on the queue.
            try: item = self._q.get_nowait()
            except queue.Empty:
                try: self.page.wait_for_timeout(40)
                except Exception: time.sleep(0.04)
                continue
            if item is None: break
            fn, fut = item
            if fut.set_running_or_notify_cancel():
                try: fut.set_result(fn(self))
                except BaseException as e: fut.set_exception(e)
        try: seal_cookies(self.profile, self.ctx.cookies())   # sealed BEFORE the browser goes; Chrome's plain DB is deleted after
        except Exception: pass
        for f in (lambda: self.ctx.close(), lambda: pw.stop(), lambda: _no_session_restore(self.profile), lambda: wipe_plain_cookies(self.profile)):
            try: f()
            except Exception: pass

    def _on_page(self, p):
        """A popup (e.g. 'Sign in with...') opens in the one visible tab instead: the member sees and controls a single page."""
        if self.page is None or p == self.page: return
        try:
            url = p.url
            p.close()
            if url and url != "about:blank":
                guard(url); self.page.goto(url, wait_until="domcontentloaded")
        except Exception: pass

    def _route(self, route):
        req = route.request; url = req.url
        try:
            sch = urllib.parse.urlsplit(url).scheme
            if sch in ("data", "blob"): return route.continue_()
            guard(url)
            if req.resource_type in ("websocket", "eventsource", "manifest") and not req.is_navigation_request(): return route.abort()
            resp = route.fetch(max_redirects=0, timeout=20000)
            loc = resp.headers.get("location")
            if 300 <= resp.status < 400 and loc:
                guard(urllib.parse.urljoin(url, loc))   # the redirect hop is checked before the browser may follow it
            return route.fulfill(response=resp)
        except BrowserError:
            self.blocked.append(_safe_url_for_log(url))
            try: return route.abort("blockedbyclient")
            except Exception: return None
        except Exception as e:
            self.errors.append(f"{type(e).__name__}: {str(e).splitlines()[0][:200]}")
            try: return route.abort()
            except Exception: return None

    def seal_now(self):
        """t946u: save the sign-ins NOW (sealed), not only when the browser closes, so a deploy or crash mid-task never loses a login the
        member just typed in."""
        try: self.call(lambda d: seal_cookies(d.profile, d.ctx.cookies()), timeout=15)
        except Exception: pass

    def call(self, fn, timeout=40):
        if self.closed: raise BrowserError("closed", "The browser is closed.", 410)
        fut = concurrent.futures.Future(); self._q.put((fn, fut))
        try: return fut.result(timeout)
        except concurrent.futures.TimeoutError: raise BrowserError("timeout", "The page didn't answer in time.", 504)

    def close(self):
        if self.closed: return
        self.closed = True; self._q.put(None); self._th.join(15)
        if self._th.is_alive(): self._kill()   # stuck inside a page call: the session has ended, so its Chrome must not outlive it

    runtime = "browser"
    def alive(self): return not self.closed and not self.dead and self._th.is_alive()

    # ---- operations (each runs on the driver thread)
    def url(self): return self.call(lambda d: d.page.url)
    def goto(self, url):
        guard(url)
        def f(d):
            try: d.page.goto(url, wait_until="domcontentloaded")
            except Exception as e:
                if "Timeout" not in str(e): raise BrowserError("load_failed", "That page didn't load.", 502)
            return d.page.url
        return self.call(f)
    def detect(self):
        def f(d):
            kinds = set(_eval(d.page, _DETECT_JS, SENSITIVE_CSS) or [])
            for fr in d.page.frames[1:]:
                if re.search(r"recaptcha|hcaptcha|turnstile|challenges\.cloudflare|arkoselabs|funcaptcha", fr.url or "", re.I): kinds.add("captcha")
            return sorted(kinds)
        return self.call(f)
    def observe(self):
        """What the agent may see: visible text (input VALUES are not part of innerText), a field list without values, the url path."""
        def f(d):
            p = d.page
            try: p.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception: pass
            raw = _eval(p, "() => (document.body && document.body.innerText) || ''") or ""
            # t945u: live, a Wikipedia section link (#Post-war_uses) changed nothing the planner could see: it only read the top of the page.
            # Read from the section the page is scrolled to (the #anchor), not always from the top.
            anchor = ""
            try: anchor = _eval(p, "() => { const h = decodeURIComponent((location.hash || '').slice(1)); const e = h && document.getElementById(h); return e ? (e.innerText || '').slice(0, 80) : ''; }") or ""
            except Exception: anchor = ""
            i = raw.find(anchor.strip()) if anchor.strip() else -1
            text = ("[…top of the page skipped…]\n" + raw[max(0, i - 200):][:12000]) if i > 2000 else raw[:12000]
            return {"url": _safe_url_for_log(p.url), "title": (p.title() or "")[:200], "text": re.sub(r"\n\s*\n+", "\n", text).strip(),
                    "fields": _eval(p, _FIELDS_JS, SENSITIVE_CSS)}
        return self.call(f)
    def controls(self):
        """launch-push: the page's visible fields and clickables, each tagged data-mbx=N (selector [data-mbx="N"]); never field values."""
        return self.call(lambda d: _eval(d.page, _CONTROLS_JS, SENSITIVE_CSS))
    def masked_png(self):
        """Agent-visible screenshot: every sensitive input and CAPTCHA widget is painted over (mask=) before the pixels leave the browser."""
        def f(d):
            p = d.page
            try: return p.screenshot(type="png", mask=[p.locator(SENSITIVE_CSS)], mask_color="#FF00FF", animations="disabled", caret="hide", timeout=SHOT_TIMEOUT_MS)
            except Exception as e:   # t945u: live, a heavy page's screenshot timed out (30s) and crashed the task; a missed shot is not fatal
                raise BrowserError("shot_failed", "The page didn't settle for a screenshot.", 504) from e
        return self.call(f)
    def student_jpeg(self):
        def f(d):
            try: return d.page.screenshot(type="jpeg", quality=60, animations="disabled", timeout=SHOT_TIMEOUT_MS)
            except Exception as e: raise BrowserError("shot_failed", "The page didn't settle for a screenshot.", 504) from e
        return self.call(f)
    def focused_sensitive(self):
        return bool(self.call(lambda d: d.page.evaluate(_FOCUS_SENSITIVE_JS, SENSITIVE_CSS)))
    def agent_fill(self, selector, value):
        def f(d):
            loc = d.page.locator(selector).first
            if loc.evaluate(_SENSITIVE_EL_JS, SENSITIVE_CSS):
                raise BrowserError("sensitive_field", "That field is for a password, code or verification: only the member types there.", 403)
            try: loc.fill(str(value)[:MAX_TYPE], timeout=CONTROL_TIMEOUT_MS)
            except Exception as e:
                if isinstance(e, BrowserError): raise
                raise BrowserError("control_unusable", "That field couldn't be typed into (hidden, covered, gone or still loading).", 409)
        return self.call(f)
    def agent_click(self, selector):
        def f(d):
            loc = d.page.locator(selector).first
            if loc.evaluate(_SENSITIVE_EL_JS, SENSITIVE_CSS):
                raise BrowserError("sensitive_field", "That control is part of a sign-in check: only the member uses it.", 403)
            try: loc.click(timeout=CONTROL_TIMEOUT_MS)   # t945u: live, a click on a hidden link timed out after 30s and crashed the whole task
            except Exception as e:
                if isinstance(e, BrowserError): raise
                raise BrowserError("control_unusable", "That control couldn't be pressed (hidden, covered, gone or still loading).", 409)
            try: d.page.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception: pass
        return self.call(f)
    def agent_enter(self, selector):
        """Press Enter in a field the agent just typed into (a search box whose button can't be pressed). Never in a sensitive field."""
        def f(d):
            loc = d.page.locator(selector).first
            if loc.evaluate(_SENSITIVE_EL_JS, SENSITIVE_CSS):
                raise BrowserError("sensitive_field", "That field is for a password, code or verification: only the member types there.", 403)
            try: loc.press("Enter", timeout=CONTROL_TIMEOUT_MS)
            except Exception as e: raise BrowserError("control_unusable", "Enter didn't work in that field.", 409) from e
            try: d.page.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception: pass
        return self.call(f)
    def wait_url(self, contains, timeout_ms=4000):
        def f(d):
            try: d.page.wait_for_url(re.compile(re.escape(contains)), timeout=timeout_ms); return True
            except Exception: return contains in (d.page.url or "")
        return self.call(f, timeout=timeout_ms / 1000 + 10)
    # student input (only ever called while the student holds the lease)
    def s_click(self, x, y): return self.call(lambda d: d.page.mouse.click(x, y))
    def s_type(self, text): return self.call(lambda d: d.page.keyboard.type(text))
    def s_key(self, key): return self.call(lambda d: d.page.keyboard.press(key))
    def s_scroll(self, dx, dy): return self.call(lambda d: d.page.mouse.wheel(dx, dy))
    def s_back(self): return self.call(lambda d: d.page.go_back(wait_until="domcontentloaded"))


def _eval(page, js, arg=None, tries=4):
    """t945u: live, a page that was still navigating after a click threw 'Execution context was destroyed' and crashed the task.
    Wait for the new page and read it again."""
    for i in range(tries):
        try: return page.evaluate(js, arg) if arg is not None else page.evaluate(js)
        except Exception as e:
            m = str(e)[:300].lower()
            if i == tries - 1 or not any(k in m for k in ("context was destroyed", "navigat", "target closed", "frame was detached", "cannot find context")): raise
            try: page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception: time.sleep(0.5)


def browser_probe(max_age_s=600) -> dict:
    """Can a member browser really start here? Cached. {state, why, channel}. Launches nothing when Playwright is missing."""
    import importlib.util
    if _PROBE.get("v") and time.time() - _PROBE.get("t", 0) < max_age_s: return dict(_PROBE["v"])
    if importlib.util.find_spec("playwright") is None:
        v = {"state": "unsupported", "why": "the playwright Python package is not installed", "channel": None}
    else:
        import tempfile
        try:
            with tempfile.TemporaryDirectory(prefix="mbprobe_", ignore_cleanup_errors=True) as td:   # Edge may hold a file a moment after exit
                d = PlaywrightDriver(Path(td), start_timeout=60); ch = d.channel; d.close()
            v = {"state": "available", "why": f"headless {ch} via Playwright, per-member persistent profile", "channel": ch}
        except BrowserError as e:
            v = {"state": "unsupported", "why": e.msg, "channel": None}
    _PROBE.update({"t": time.time(), "v": v}); return dict(v)
_PROBE: dict = {}


def _desktop_flag():
    try:
        from . import desktop_runtime as dr
        p = dr.probe()
        return {"state": p["state"], "why": p["why"], "missing": p["missing"]}
    except Exception as e:
        return {"state": "unsupported", "why": f"desktop runtime module unavailable: {type(e).__name__}", "missing": []}


def capabilities(probe: dict | None = None) -> dict:
    """Honest flags for the member browser (states as in agentpc.sandbox.STATES). probe=None reads the cached probe without launching."""
    p = probe if probe is not None else (dict(_PROBE["v"]) if _PROBE.get("v") else None)
    import importlib.util
    if p is None:
        if importlib.util.find_spec("playwright") is None: p = {"state": "unsupported", "why": "the playwright Python package is not installed"}
        else: p = {"state": "unverified", "why": "Playwright present; a browser has not been launched on this host yet (the first session or browser_probe() checks it)"}
    return {
        "member_browser": {"state": p["state"], "why": p["why"]},
        "human_takeover": {"state": p["state"] if p["state"] != "available" else "available", "why": "login / one-time code / CAPTCHA / 2-step prompts pause the agent and notify the member, who takes control and hands back"},
        "agent_password_entry": {"state": "unsupported", "why": "by design: the agent never types passwords, one-time codes or card numbers and never reads their values"},
        "captcha_solving": {"state": "unsupported", "why": "by design: CAPTCHAs and bot checks are never solved or bypassed by the agent; the member does them"},
        "anti_bot_bypass": {"state": "unsupported", "why": "no stealth or fingerprint evasion: a site that blocks automated browsers stays blocked and is reported"},
        "file_downloads": {"state": "unsupported", "why": "downloads are refused in the member browser (accept_downloads=False)"},
        "file_uploads": {"state": "unsupported", "why": "the member browser has no file picker bridge yet"},
        "native_desktop_apps": _desktop_flag(),
        "viewer_tokens": {"state": "available", "why": "frames need a short-lived viewer token bound to tenant, member, session and sign-in; control needs the lease; Origin/Referer checked on every control request"},
        "restart_survival": {"state": "unsupported", "why": "a live browser/desktop cannot survive a server restart; its durable history does, and the record is marked failed (runtime_lost_restart), never running"},
        "recordings": {"state": "unsupported", "why": "by design: no video recording; masked agent screenshots are deleted after the artifact window unless the member keeps the session for review"},
        "internal_addresses": {"state": "unsupported", "why": "private, loopback and metadata addresses and browser-internal pages are refused (SSRF guard on every request)"},
        "multi_worker": {"state": "available" if WORKER_URL else "unverified", "why": "a live session lives in the process that started it; every web process listens on its own loopback port (or OPERATOR_WORKER_URL) and requests are forwarded to the process holding the session (t945u)"},
    }


# ------------------------------------------------------------------ durable record (workspace database): survives a restart as HISTORY
_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS browser_sessions(id TEXT PRIMARY KEY, tenant TEXT, username TEXT, mkey TEXT, task_id TEXT, runtime TEXT, goal TEXT,
       start_host TEXT, state TEXT, reason TEXT, created REAL, updated REAL, expires_at REAL, ended REAL, boot TEXT, heartbeat REAL, step INTEGER,
       steps INTEGER, inflight TEXT, effects TEXT, retained_until REAL, artifacts_deleted INTEGER DEFAULT 0, last_obs TEXT)""",
    """CREATE TABLE IF NOT EXISTS browser_session_history(session_id TEXT, n INTEGER, at REAL, from_state TEXT, to_state TEXT, by TEXT, reason TEXT,
       PRIMARY KEY(session_id, n))""",
    "CREATE INDEX IF NOT EXISTS browser_sessions_member ON browser_sessions(tenant, username, state)",
]
_DB_READY: set = set()

def _db_ensure():
    from .. import db
    k = str(db.path())
    if db.prepared(_DB_READY, "browser_sessions"): return db
    for q in _SCHEMA: db.x(q)
    if "worker_url" not in {r["name"] for r in db.q("PRAGMA table_info(browser_sessions)")}: db.x("ALTER TABLE browser_sessions ADD COLUMN worker_url TEXT")
    _DB_READY.add(k); return db

def _in_ctx(s, fn):
    """Run fn in the session's own workspace binding (the reaper and agent threads have none of their own)."""
    try: return s.ctx.copy().run(fn)
    except Exception: return None


STATE_TEXT = {
    "student_disconnected": "Your control window lost connection. The browser is held as it is; the assistant does not take over.",
    "approval_expired": "Your approval for this task ran out. Renew it, then hand back.",
    "approval_revoked": "You withdrew approval, so the task stopped.",
    "connection_changed": "The connected account changed while you were signing in, so the task stopped instead of running on a different account.",
    "connection_revoked": "The connected account was disconnected, so the task stopped.",
    "task_changed": "The task changed after you approved it, so it stopped.",
    "task_not_active": "The task this browser was working on is no longer active, so it stopped.",
    "handoff_timeout": "Nobody signed in for a while, so the session closed.",
    "permission_timeout": "Nobody answered the permission request for a while, so the session closed.",
    "session_expired": "This session reached its time limit and closed.",
    "runtime_terminated": "The browser/desktop process stopped unexpectedly. Nothing more is being done in it.",
    "runtime_lost_restart": "The server restarted, and a live browser/desktop can't survive that. The task is not running any more.",
    "runtime_unavailable": "The browser/desktop couldn't start on this server.",
    "start_timeout": "The browser didn't start in time, so the task was stopped. Nothing was opened.",
    "agent_stalled": "The task stopped moving, so it was ended and its browser closed. Ask again to restart it.",
    "member_cancelled": "You cancelled this task.",
    "wrong_account": "The site is signed in to a different account than the task expected, so nothing more was done.",
}

def _why(reason): return STATE_TEXT.get(reason, str(reason or "").replace("_", " "))


def _h(tok): return hashlib.sha256(tok.encode()).hexdigest()

class Session:
    def __init__(self, sid, tenant, username, mkey, task_id, goal, start_url, plan, binding, approval, artifacts: Path, profile: Path, ttl_s, ctx,
                 runtime="browser", app=None):
        self.id, self.tenant, self.username, self.mkey = sid, tenant, username, mkey
        self.task_id, self.goal, self.start_url, self.plan = task_id, goal, start_url, plan
        self.binding, self.approval = binding, approval
        self.artifacts, self.profile = artifacts, profile
        self.runtime, self.app = runtime, app
        self.state, self.reason, self.controller = "created", "", None
        self.cursor = 0; self.created = time.time(); self.expires_at = self.created + ttl_s; self.since = self.created
        self.lease_hash = None; self.lease_expires = 0.0; self.lease_n = 0
        self.history: list[dict] = []; self.needs: dict | None = None; self.driver = None; self.ctx = ctx
        self.lock = threading.RLock(); self.run_lock = threading.Lock(); self.inputs = 0; self.result = None; self.shots: list[str] = []
        self.permits: dict = {}; self.effects: list[dict] = []; self.inflight: dict | None = None; self.viewers: dict = {}; self.view_epoch = 0
        self.last_obs: dict = {}; self.retained_until = None; self.artifacts_deleted = False; self.ended = None; self.hb_at = 0.0; self.verified: dict | None = None
        # launch-push: a chat web task drives the browser one step at a time. planner(s, d) -> next step dict or None (done);
        # shoot_every: a masked screenshot after every step (on_shot(s, name, png) may read it); planned: steps the planner added
        self.planner = None; self.shoot_every = False; self.on_shot = None; self.planned = 0; self.summary = None; self.on_end = None; self.meter = None

    @property
    def start_host(self):
        return f"desktop:{self.app}" if self.runtime == "desktop" else urllib.parse.urlsplit(self.start_url).netloc

    def public(self) -> dict:
        """What the member's own UI sees. No lease token, no field values, no profile path."""
        with self.lock:
            return self._snapshot()

    def _snapshot(self) -> dict:
        now = time.time()
        return {"id": self.id, "state": self.state, "reason": self.reason, "why": _why(self.reason) if self.reason else "", "controller": self.controller,
                "task_id": self.task_id, "goal": self.goal, "runtime": self.runtime, "app": self.app, "live": True,
                "start_host": self.start_host, "step": self.cursor, "steps": len(self.plan), "needs_you": self.needs,
                "created": self.created, "expires_at": self.expires_at, "lease_expires": self.lease_expires if self.controller == "student" else None,
                "approval": {"expires_at": self.approval.get("expires_at"), "revoked": bool(self.approval.get("revoked")), "renewals": self.approval.get("renewals", 0)},
                "connection": self.binding.get("connection_id"), "result": self.result, "terminal": self.state in TERMINAL,
                "viewers": sum(1 for t in self.viewers.values() if now - t < 10), "last_observation": self.last_obs or None,
                "effects": [{k: e[k] for k in ("step", "label", "state")} for e in self.effects],
                "inflight": {"step": self.inflight["step"], "label": self.inflight["label"]} if self.inflight else None,
                "retained_until": self.retained_until, "artifacts": {"shots": len(self.shots), "deleted": self.artifacts_deleted},
                "history_n": len(self.history),
                "history": [{k: h[k] for k in ("n", "at", "from", "to", "by", "reason")} for h in self.history[-20:]]}


def plan_hash(task_id, goal, start_url, plan):
    return hashlib.sha256(json.dumps([task_id, goal, start_url, plan], sort_keys=True, default=str).encode()).hexdigest()


def _step_label(step):
    if step.get("label"): return step["label"]
    do = step["do"]
    if do == "goto": return "Open " + _safe_url_for_log(step["url"])
    if do in ("click", "fill"): return f"{do.capitalize()} {step['selector'][:60]}"
    if do == "type": return "Type text"
    if do == "key": return f"Press {step['key']}"
    if do == "click_at": return f"Click at {int(step['x'])},{int(step['y'])}"
    return do.replace("_", " ")


def _record_public(row, hist):
    """A durable record (no live runtime in this process) shaped like Session.public()."""
    return {"id": row["id"], "state": row["state"], "reason": row["reason"], "why": _why(row["reason"]) if row["reason"] else "", "controller": None,
            "task_id": row["task_id"], "goal": row["goal"], "runtime": row["runtime"], "app": None, "live": False, "start_host": row["start_host"],
            "step": row["step"], "steps": row["steps"], "needs_you": None, "created": row["created"], "expires_at": row["expires_at"],
            "lease_expires": None, "terminal": row["state"] in TERMINAL, "result": None, "viewers": 0,
            "last_observation": json.loads(row["last_obs"] or "{}") or None, "effects": json.loads(row["effects"] or "[]"),
            "inflight": json.loads(row["inflight"]) if row["inflight"] else None, "retained_until": row["retained_until"],
            "artifacts": {"deleted": bool(row["artifacts_deleted"])}, "history_n": len(hist),
            "history": [{"n": h["n"], "at": h["at"], "from": h["from_state"], "to": h["to_state"], "by": h["by"], "reason": h["reason"]} for h in hist[-20:]]}


class Manager:
    def __init__(self):
        self._s: dict[str, Session] = {}; self._lock = threading.RLock(); self.driver_factory = PlaywrightDriver
        self.desktop_factory = None   # None -> desktop_runtime.LinuxDesktopDriver (tests plug a controlled fake here)
        self.task_checkers: list = []; self._reaper = None; self.account_checkers: list = []

    # ---- lookup with ownership (never reveals another member's session: 404 for both "missing" and "not yours")
    def get(self, sid, tenant, username) -> Session:
        with self._lock: s = self._s.get(str(sid or ""))
        if not s or s.tenant != tenant or s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
        self._tick(s); return s

    def find(self, sid, tenant, username):
        """Live session, or else the member's own durable record (after a restart), or None. Never another member's."""
        try: return self.get(sid, tenant, username)
        except BrowserError: pass
        self.reconcile_restart(tenant, username)
        try:
            db = _db_ensure()
            row = db.q("SELECT * FROM browser_sessions WHERE id=? AND tenant=? AND username=?", (str(sid or ""), tenant, username), one=True)
            if not row: return None
            hist = db.q("SELECT * FROM browser_session_history WHERE session_id=? ORDER BY n", (row["id"],))
            return _record_public(row, hist)
        except Exception: return None

    def current(self, tenant, username):
        self.reconcile_restart(tenant, username)
        with self._lock: xs = [s for s in self._s.values() if s.tenant == tenant and s.username == username]
        for s in xs: self._tick(s)
        live = [s for s in xs if s.state not in TERMINAL]
        return (live or sorted(xs, key=lambda s: s.created))[-1] if (live or xs) else None

    def all(self):
        with self._lock: return list(self._s.values())

    def history(self, sid, tenant, username, after=0):
        """Full durable state history of one of the member's sessions (also after a restart)."""
        r = self.find(sid, tenant, username)
        if r is None: raise BrowserError("not_found", "No such browser session.", 404)
        db = _db_ensure()
        return [{"n": h["n"], "at": h["at"], "from": h["from_state"], "to": h["to_state"], "by": h["by"], "reason": h["reason"]}
                for h in db.q("SELECT * FROM browser_session_history WHERE session_id=? AND n>? ORDER BY n", (str(sid), int(after or 0)))]

    def list_records(self, tenant, username, limit=20):
        self.reconcile_restart(tenant, username)
        db = _db_ensure()
        rows = db.q("SELECT * FROM browser_sessions WHERE tenant=? AND username=? ORDER BY created DESC LIMIT ?", (tenant, username, max(1, min(int(limit), 100))))
        return [_record_public(r, []) for r in rows]

    # ---- start
    def start(self, user, tenant, *, start_url=None, plan=None, goal="", task_id=None, connection_id=None, approval_ttl_s=APPROVAL_TTL_S,
              ttl_s=SESSION_TTL_S, root: Path | None = None, run=True, runtime="browser", app=None, expect_account=None) -> Session:
        username = (user or {}).get("username") or ""
        if not username: raise BrowserError("no_member", "Sign in first.", 401)
        if runtime not in ("browser", "desktop"): raise BrowserError("bad_runtime", "Runtime is browser or desktop.", 400)
        if runtime == "browser":
            start_url = guard(start_url)
        else:
            from . import desktop_runtime as dr
            app = app or "editor"
            if app not in dr.apps(): raise BrowserError("bad_app", f"'{app}' is not an allow-listed desktop app.", 400)
            start_url = ""
        plan = _check_plan(plan or [], runtime)
        with _member_lock(member_key(tenant, username)):
            return self._start_locked(user, tenant, username, start_url=start_url, plan=plan, goal=goal, task_id=task_id, connection_id=connection_id,
                                      approval_ttl_s=approval_ttl_s, ttl_s=ttl_s, root=root, run=run, runtime=runtime, app=app, expect_account=expect_account)

    def _start_locked(self, user, tenant, username, *, start_url, plan, goal, task_id, connection_id, approval_ttl_s, ttl_s, root, run, runtime, app,
                      expect_account) -> Session:
        busy = ("Your browser is still working on another task. Open the browser pane to watch it, approve its next step or cancel it, then try again."
                if runtime == "browser" else "Your computer is already working on a task. Cancel it or hand it back first.")
        if self.owner_elsewhere(tenant, username):   # the member's task is live in the OTHER web process
            raise BrowserError("busy", busy, 409)
        with self._lock:
            for s in self._s.values():
                if s.tenant == tenant and s.username == username: self._tick(s)
            if any(s.tenant == tenant and s.username == username and s.state not in TERMINAL for s in self._s.values()):
                raise BrowserError("busy", busy, 409)
        if runtime == "browser":
            cap = capacity(self)
            if not cap["ok"]:
                if cap["why"] == "at_capacity":
                    raise BrowserError("at_capacity", f"All {cap['max']} web browsers on this server are busy. Your task is queued and starts when one frees up.", 429)
                raise BrowserError("low_memory", "The server is short of memory right now, so a new browser can't start safely. Your task is queued.", 503)
        mkey = member_key(tenant, username)
        root = root or root_dir()
        sid = secrets.token_urlsafe(12).replace("-", "a").replace("_", "b")
        art = root / "sessions" / sid; (art / "shots").mkdir(parents=True, exist_ok=True)
        prof = profile_dir(root, mkey) if runtime == "browser" else (root / "desktop_homes" / mkey)
        prof.mkdir(parents=True, exist_ok=True)
        binding = {"task_id": str(task_id or f"browser-{sid}"), "connection_id": connection_id, "connection_gen": None, "plan_hash": None,
                   "account": (str(expect_account)[:120] if expect_account else None)}
        if connection_id:
            gen, st = _conn_read(connection_id)
            if st in ("revoked", "refresh_failed", "not_configured"): raise BrowserError("connection_unavailable", f"The {connection_id} connection isn't connected ({st}).", 409)
            binding["connection_gen"] = gen
        binding["plan_hash"] = plan_hash(binding["task_id"], goal, start_url, plan)
        approval = {"id": secrets.token_hex(8), "by": username, "at": time.time(), "expires_at": time.time() + approval_ttl_s, "revoked": False,
                    "scope": binding["plan_hash"], "renewals": 0}
        s = Session(sid, tenant, username, mkey, binding["task_id"], str(goal or "")[:300], start_url, plan, binding, approval, art, prof, ttl_s,
                    contextvars.copy_context(), runtime=runtime, app=app)
        with self._lock: self._s[sid] = s
        self._record(s, None, "created", username, "authorised")
        self._to(s, "starting", "system", "launching_" + runtime)
        try:
            if runtime == "browser": s.driver = self.driver_factory(prof)   # raises DriverUnavailable with the exact reason
            else:
                fac = self.desktop_factory
                if fac is None:
                    from . import desktop_runtime as dr
                    fac = dr.LinuxDesktopDriver
                s.driver = fac(prof, app=app)
        except BrowserError as e:
            self._to(s, "failed", "system", "runtime_unavailable")
            self._emit(s, "failed", f"Couldn't start your {runtime}: {e.msg}", key="start_failed", final=True)
            raise
        except Exception as e:
            # t997u: any other launch error left the session 'starting' for its whole 30 minutes, and the member was told their
            # browser was "still working" on a task that never began.
            self._to(s, "failed", "system", "runtime_unavailable")
            self._emit(s, "failed", f"Couldn't start your {runtime}. Nothing was opened.", key="start_failed", final=True)
            raise DriverUnavailable(f"The {runtime} couldn't start ({type(e).__name__}).") from e
        if s.state in TERMINAL:   # ended while the browser was still launching (start_timeout): the late browser is closed, not kept
            self._close(s)
            raise DriverUnavailable(f"The {runtime} didn't start in time.")
        ch = getattr(s.driver, "channel", None)
        if ch and isinstance(s.driver, PlaywrightDriver):   # a real launch just succeeded: the capability flag says so from now on
            _PROBE.update({"t": time.time(), "v": {"state": "available", "why": f"headless {ch} via Playwright, per-member persistent profile", "channel": ch}})
        self._to(s, "running", "agent", "started")
        self._audit(s, "browser_session_started", _safe_url_for_log(start_url) or f"desktop:{app}")
        self._start_reaper()
        if run: self.run_async(s)
        return s

    # ---- transitions
    def _to(self, s: Session, new, by, reason="", *, needs=None):
        with s.lock:
            old = s.state
            if new not in TRANSITIONS.get(old, set()):
                raise BrowserError("bad_transition", f"Can't go from {old} to {new}.", 409)
            # Pollers and transition callbacks must see the prompt as soon as
            # the waiting state is visible, even while history is being saved.
            if new in WAITING_STATES and not needs:
                raise BrowserError("missing_prompt", "The browser needs a prompt before pausing for a member.", 409)
            s.reason, s.since = str(reason or "")[:200], time.time()
            if new in WAITING_STATES:
                s.needs = {**needs, "since": s.since}
            s.controller = CONTROLLER.get(new)
            if s.controller != "student": s.lease_hash, s.lease_expires = None, 0.0
            if new not in ("login_required", "student_control", "paused", "permission_required", "disconnected", "reconnecting"): s.needs = None
            if new in _ENDS: s.ended = s.ended or time.time(); s.view_epoch += 1   # old viewer tokens die with the session
            s.state = new
            self._record(s, old, new, by, reason)
            self._transition_event(s, old, new, reason)
        if new in TERMINAL: self._close(s)
        return s

    def _record(self, s, old, new, by, reason):
        h = {"n": len(s.history) + 1, "at": time.time(), "from": old, "to": new, "by": by, "reason": str(reason or "")[:200]}
        s.history.append(h)
        try:
            (s.artifacts / "state.json").write_text(json.dumps({"id": s.id, "state": s.state, "reason": s.reason, "task_id": s.task_id, "step": s.cursor,
                                                                "steps": len(s.plan), "history": s.history[-50:]}, default=str), encoding="utf-8")
        except Exception: pass
        def go():
            db = _db_ensure()
            db.x("INSERT OR IGNORE INTO browser_session_history(session_id,n,at,from_state,to_state,by,reason) VALUES(?,?,?,?,?,?,?)",
                 (s.id, h["n"], h["at"], old, new, str(by)[:80], h["reason"]))
            self._persist_row(s, db)
        _in_ctx(s, go)

    def _persist_row(self, s, db=None):
        db = db or _db_ensure()
        db.x("INSERT OR REPLACE INTO browser_sessions(id,tenant,username,mkey,task_id,runtime,goal,start_host,state,reason,created,updated,expires_at,ended,boot,"
             "heartbeat,step,steps,inflight,effects,retained_until,artifacts_deleted,last_obs,worker_url) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
             (s.id, s.tenant, s.username, s.mkey, s.task_id, s.runtime, s.goal, s.start_host, s.state, s.reason, s.created, time.time(), s.expires_at,
              s.ended, BOOT, time.time(), s.cursor, len(s.plan), json.dumps(s.inflight) if s.inflight else None,
              json.dumps([{k: e[k] for k in ("step", "label", "state")} for e in s.effects]), s.retained_until, int(s.artifacts_deleted),
              json.dumps(s.last_obs or {}), WORKER_URL or None))

    def _persist(self, s): _in_ctx(s, lambda: self._persist_row(s))

    # ---- typed progress for chat (operator_ai/task_events): one safe line per meaningful change, never per keystroke
    def _emit(self, s, kind, summary, key=None, **kw):
        def go():
            from .. import task_events as te
            return te.emit(kind, task_id=s.task_id, member=s.username, tenant=s.tenant, summary=summary, source="member_" + s.runtime,
                           account=s.binding.get("account") or s.start_host, title=s.goal or f"{s.runtime} task", dedupe=f"bs:{s.id}:{key}" if key else None, **kw)
        try: return s.ctx.copy().run(go)
        except Exception: return None

    def _transition_event(self, s, old, new, reason):
        n = len(s.history); k = f"h{n}"
        if new == "running" and old == "starting":
            self._emit(s, "action_started", (f"Started: \"{s.goal}\" ({s.start_host})" if s.goal else f"Started your task ({s.start_host})"), key=k, source_seq=n)
        elif new == "student_control":
            self._emit(s, "milestone", "You have control of the " + s.runtime + ". The assistant is hands-off until you hand back.", key=k, phase="waiting", source_seq=n, actor=f"member:{s.username}")
        elif new == "disconnected":
            self._emit(s, "blocker", _why("student_disconnected"), key=k, source_seq=n)
        elif new == "reconnecting":
            self._emit(s, "milestone", "Reconnecting your control window; checking the session is still alive first.", key=k, phase="waiting", source_seq=n)
        elif new == "paused":
            self._emit(s, "blocker", "Paused: " + _why(reason), key=k, source_seq=n)
        elif new == "handback_pending":
            self._emit(s, "milestone", "You handed back. Checking the task, approval and account before continuing.", key=k, phase="preparing", source_seq=n, actor=f"member:{s.username}")
        elif new == "resumed":
            self._emit(s, "milestone", (f"Carrying on with the same task from where you left it (step {s.cursor + 1}); nothing is redone from the start." if s.planner is not None or s.cursor >= len(s.plan) else f"Continuing the same task from step {s.cursor + 1} of {len(s.plan)} (nothing is redone from the start)."), key=k, source_seq=n)
        elif new == "failed":
            self._emit(s, "failed", "Stopped: " + _why(reason), key=k, source_seq=n)
        elif new == "expired":
            self._emit(s, "failed", "Ended: " + _why(reason), key=k, source_seq=n)
        elif new == "canceled":
            self._emit(s, "canceled", "Cancelled by you." if reason == "member_cancelled" else "Cancelled: " + _why(reason), key=k, source_seq=n, actor=f"member:{s.username}")
        elif new == "retained_for_review":
            self._emit(s, "observation", "Kept for your review until " + time.strftime("%d %b %Y", time.gmtime(s.retained_until or 0)) + "; delete it any time.", key=k, source_seq=n)
        if new in ("failed", "canceled", "expired") and s.inflight:
            inf = s.inflight
            self._emit(s, "outcome_unknown", f"'{inf['label']}' was in progress when this stopped; whether it went through is unknown. Check before trying again.",
                       key=f"inflight{inf['step']}", action_id=inf["action_id"], effect="unknown", source_seq=n)

    def _close(self, s):
        from .. import notifications, swallowed
        try:
            _in_ctx(s, lambda: notifications.resolve_handoff(s.username,s.id))
        except Exception as exc:
            swallowed.note("browser_session.resolve_handoff",exc)
        d, s.driver = s.driver, None
        if d is not None:
            try: d.close()
            except Exception: pass
        cb, s.on_end = getattr(s, "on_end", None), None   # launch-push: a web task settles its browser minutes once, when it ends
        if cb is not None: _in_ctx(s, lambda: cb(s))

    def _tick(self, s: Session):
        """Lazy clock: session expiry, a dead runtime, a stale student lease (-> disconnected -> paused, never the agent), unanswered requests."""
        now = time.time()
        with s.lock:
            if s.state in TERMINAL: return
            if now >= s.expires_at:
                self._to(s, "expired", "system", "session_expired"); self._audit(s, "browser_session_expired", "ttl"); return
            if s.state in ("created", "starting") and now - s.created > START_MAX_S:
                self._to(s, "failed", "system", "start_timeout"); self._audit(s, "browser_start_timeout", s.runtime); return
            idle = getattr(s, "agent_idle_at", 0.0)
            if s.state in AGENT_STATES and idle and now - max(idle, s.since) > AGENT_IDLE_S and not s.run_lock.locked():
                # the agent thread left without ending or pausing the task: nothing will ever move it on, so free its browser now
                self._to(s, "failed", "system", "agent_stalled"); self._audit(s, "browser_agent_stalled", s.runtime); return
            d = s.driver
            if d is not None and s.state not in ("created", "starting") and hasattr(d, "alive") and not d.alive():
                self._to(s, "failed", "system", "runtime_terminated"); self._audit(s, "browser_runtime_terminated", s.runtime); return
            if s.state == "student_control" and s.lease_expires and now > s.lease_expires:
                self._to(s, "disconnected", "system", "student_disconnected")
                self._audit(s, "browser_lease_lapsed", "disconnected"); return
            if s.state == "disconnected" and now - s.since > DISCONNECT_GRACE_S:
                self._to(s, "paused", "system", "student_disconnected"); return
            if s.state == "login_required" and now - s.since > HANDOFF_WAIT_S:
                self._to(s, "expired", "system", "handoff_timeout"); self._audit(s, "browser_handoff_timeout", "expired"); return
            if s.state == "permission_required" and now - s.since > HANDOFF_WAIT_S:
                self._to(s, "expired", "system", "permission_timeout"); return

    def _heartbeat(self, s):
        """The runtime is alive in THIS process: durable heartbeat (restart detection) + chat liveness for working states."""
        now = time.time()
        if s.state in TERMINAL or now - s.hb_at < HB_EVERY_S: return
        s.hb_at = now
        def go():
            db = _db_ensure(); db.x("UPDATE browser_sessions SET heartbeat=?, boot=? WHERE id=?", (now, BOOT, s.id))
            if s.state in AGENT_STATES:
                from .. import task_events as te
                te.heartbeat(task_id=s.task_id, member=s.username, tenant=s.tenant, source="member_" + s.runtime)
        _in_ctx(s, go)

    def sweep(self):
        for s in self.all():
            try:
                self._tick(s); self._heartbeat(s); self._retention(s)
            except Exception: pass
        if self is MANAGER: publish_live(self)   # t945u: box-wide browser count for the other web process

    def _start_reaper(self):
        if self._reaper and self._reaper.is_alive(): return
        def loop():
            while True:
                time.sleep(5)
                try: self.sweep()
                except Exception: pass
        self._reaper = threading.Thread(target=loop, name="member-browser-reaper", daemon=True); self._reaper.start()

    # ---- restart reconciliation: a durable record whose runtime is gone is never shown as running
    def reconcile_restart(self, tenant=None, username=None, now=None) -> int:
        now = now or time.time(); n = 0
        try: db = _db_ensure()
        except Exception: return 0
        sql = "SELECT * FROM browser_sessions WHERE state NOT IN ('completed','canceled','expired','failed','retained_for_review')"
        args: list = []
        if tenant is not None: sql += " AND tenant=?"; args.append(tenant)
        if username is not None: sql += " AND username=?"; args.append(username)
        for row in db.q(sql, tuple(args)):
            with self._lock: here = row["id"] in self._s
            if here or (row["boot"] == BOOT) or now - float(row["heartbeat"] or 0) < ORPHAN_S: continue
            if db.xn("UPDATE browser_sessions SET state='failed', reason='runtime_lost_restart', ended=?, updated=? WHERE id=? AND state=?",
                     (now, now, row["id"], row["state"])) != 1: continue
            hn = (db.q("SELECT COALESCE(MAX(n),0) m FROM browser_session_history WHERE session_id=?", (row["id"],), one=True)["m"] or 0) + 1
            db.x("INSERT OR IGNORE INTO browser_session_history(session_id,n,at,from_state,to_state,by,reason) VALUES(?,?,?,?,?,?,?)",
                 (row["id"], hn, now, row["state"], "failed", "system", "runtime_lost_restart"))
            from .. import task_events as te
            te.safe_emit("failed", task_id=row["task_id"], member=row["username"], tenant=row["tenant"], summary="Stopped: " + _why("runtime_lost_restart"),
                         source="member_" + (row["runtime"] or "browser"), dedupe=f"bs:{row['id']}:h{hn}", source_seq=hn)
            if row["inflight"]:
                inf = json.loads(row["inflight"])
                te.safe_emit("outcome_unknown", task_id=row["task_id"], member=row["username"], tenant=row["tenant"], action_id=inf.get("action_id"), effect="unknown",
                             summary=f"'{inf.get('label')}' was in progress when the server restarted; whether it went through is unknown. It is not repeated.",
                             source="member_" + (row["runtime"] or "browser"), dedupe=f"bs:{row['id']}:inflight{inf.get('step')}", source_seq=hn)
            n += 1
        return n

    def owner_elsewhere(self, tenant, username, sid=None, now=None):
        """The member's live session held by ANOTHER running web process: {id, worker_url}, or None. Live = not ended and that process's
        heartbeat is fresh; a stale one is left to reconcile_restart. Read-only, so this can never fail or duplicate a session."""
        now = now or time.time()
        try:
            db = _db_ensure()
            sql = ("SELECT id, worker_url FROM browser_sessions WHERE tenant=? AND username=? AND boot<>? AND heartbeat>=? "
                   "AND state NOT IN ('completed','canceled','expired','failed','retained_for_review')")
            args = [tenant, username, BOOT, now - ORPHAN_S]
            if sid is not None: sql += " AND id=?"; args.append(str(sid))
            for row in db.q(sql + " ORDER BY created DESC", tuple(args)):
                with self._lock:
                    if row["id"] in self._s: continue
                return {"id": row["id"], "worker_url": row["worker_url"]}
        except Exception: pass
        return None

    # ---- student control
    def take_control(self, s: Session, username) -> str:
        """Student takes the wheel. Returns the lease token (shown once; only its hash is kept)."""
        with s.lock:
            self._tick(s)
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state == "student_control": raise BrowserError("already_controlled", "You already have control in another window. Use Reconnect there or here.", 409)
            if s.state == "disconnected": return self.reconnect(s, username)
            if s.state not in TAKE_FROM: raise BrowserError("bad_transition", f"Can't take control while the session is {s.state}.", 409)
            self._to(s, "student_control", username, "take_control")
            return self._new_lease(s)

    def reconnect(self, s: Session, username) -> str:
        """Same member, new window (reload) or back after a lost connection: the lease rotates so only the newest window controls.
        Nothing is replayed: the student sees the runtime exactly as it is now."""
        with s.lock:
            self._tick(s)
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state == "student_control":
                self._record(s, s.state, s.state, username, "reconnect")
                return self._new_lease(s)
            if s.state == "disconnected":
                self._to(s, "reconnecting", username, "reconnect")
                d = s.driver
                if d is None or (hasattr(d, "alive") and not d.alive()):
                    self._to(s, "failed", "system", "runtime_terminated")
                    raise BrowserError("runtime_gone", _why("runtime_terminated"), 410)
                self._to(s, "student_control", username, "reconnected")
                return self._new_lease(s)
            if s.state in TAKE_FROM: return self.take_control(s, username)
            raise BrowserError("bad_transition", f"Can't reconnect while the session is {s.state}.", 409)

    def _new_lease(self, s):
        tok = secrets.token_urlsafe(24); s.lease_hash = _h(tok); s.lease_expires = time.time() + LEASE_S; s.lease_n += 1
        return tok

    def _check_lease(self, s: Session, lease):
        self._tick(s)
        if s.state != "student_control" or s.controller != "student":
            raise BrowserError("not_in_control", f"You don't have control (the session is {s.state}).", 409)
        if not isinstance(lease, str) or not s.lease_hash or not hmac.compare_digest(_h(lease), s.lease_hash):
            raise BrowserError("bad_lease", "Another window has control of this browser now.", 409)

    def heartbeat(self, s, lease):
        with s.lock:
            self._check_lease(s, lease); s.lease_expires = time.time() + LEASE_S; return s.lease_expires

    def student_input(self, s: Session, lease, ev: dict):
        """Click / type / key / scroll / navigate / back from the controlling student only. Keystrokes are never logged or stored."""
        with s.lock:
            self._check_lease(s, lease)
            s.lease_expires = time.time() + LEASE_S
            d = s.driver
            if d is None: raise BrowserError("closed", "The browser is closed.", 410)
            k = str((ev or {}).get("kind") or "")
            try:
                if k == "click":
                    x, y = float(ev.get("x")), float(ev.get("y"))
                    if not (0 <= x <= VIEWPORT[0] and 0 <= y <= VIEWPORT[1]): raise BrowserError("bad_input", "Click outside the page.", 400)
                    d.s_click(x, y)
                elif k == "type":
                    t = ev.get("text")
                    if not isinstance(t, str) or not t or len(t) > MAX_TYPE: raise BrowserError("bad_input", "Nothing to type.", 400)
                    d.s_type(t)
                elif k == "key":
                    key = str(ev.get("key") or "")
                    if not KEYS_OK.match(key): raise BrowserError("bad_input", "That key isn't supported.", 400)
                    d.s_key(key)
                elif k == "scroll":
                    d.s_scroll(max(-3000, min(3000, float(ev.get("dx") or 0))), max(-3000, min(3000, float(ev.get("dy") or 0))))
                elif k == "navigate":
                    d.goto(str(ev.get("url") or ""))
                elif k == "back": d.s_back()
                else: raise BrowserError("bad_input", "Unknown input.", 400)
            except (TypeError, ValueError): raise BrowserError("bad_input", "Bad input.", 400)
            s.inputs += 1
            return {"ok": True, "lease_expires": s.lease_expires}

    def student_frame(self, s: Session, lease, viewer=None) -> bytes:
        """Live view for the controlling student: rendered in memory, never written anywhere, never given to the agent."""
        with s.lock:
            self._check_lease(s, lease)
            s.lease_expires = time.time() + LEASE_S
            if viewer: s.viewers[viewer] = time.time()
            if s.driver is None: raise BrowserError("closed", "The browser is closed.", 410)
            return s.driver.student_jpeg()

    def view_frame(self, s: Session, viewer=None) -> bytes:
        """The member's watch view while the agent works or waits: the masked agent view (PNG), not stored. A viewer coming or going
        never changes the session state (background work continues without a pane)."""
        with s.lock:
            self._tick(s)
            if s.state == "student_control": raise BrowserError("not_in_control", "Use your control window's lease to see the live page.", 409)
            if s.driver is None: raise BrowserError("closed", "The browser is closed.", 410)
            if viewer: s.viewers[viewer] = time.time()
            return s.driver.masked_png()

    def handback(self, s: Session, username, lease=None, run=True):
        """Student presses Hand back: revalidate the task binding; on success the agent resumes the SAME task from the CURRENT page."""
        with s.lock:
            self._tick(s)
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state == "student_control": self._check_lease(s, lease)
            elif s.state != "paused": raise BrowserError("bad_transition", f"Nothing to hand back (the session is {s.state}).", 409)
            signed_host = (s.needs or {}).get("host") if "password" in ((s.needs or {}).get("kinds") or []) else None
            self._to(s, "handback_pending", username, "hand_back")
            ok, why, fatal = self.revalidate(s)
            if not ok:
                self._to(s, "failed" if fatal else "paused", "system", why)
                self._audit(s, "browser_resume_refused", why)
                return s
            self._to(s, "resumed", "system", "binding_ok")
            self._audit(s, "browser_resumed", f"step {s.cursor}/{len(s.plan)}")
            if signed_host and getattr(s, "profile", None): mark_signed_in(s.profile, signed_host)
            if s.driver is not None and hasattr(s.driver, "seal_now"): s.driver.seal_now()   # t946u: the member's new sign-in is kept from now on
        if run: self.run_async(s)
        return s

    def permit(self, s: Session, username, step, run=True):
        """The member's explicit go-ahead for ONE consequential step (bound to the plan, the step index and the current site)."""
        with s.lock:
            self._tick(s)
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state != "permission_required" or not s.needs or s.needs.get("step") != step:
                raise BrowserError("bad_transition", "There's no permission request for that step right now.", 409)
            ok, why, fatal = self.revalidate(s)
            if not ok:
                self._to(s, "failed" if fatal else "paused", "system", why); return s
            s.permits[int(step)] = {"by": username, "at": time.time(), "plan_hash": s.binding["plan_hash"], "host": s.needs.get("host") or ""}
            self._audit(s, "browser_step_permitted", f"step {step}")
            self._to(s, "resumed", username, "permission_given")
        if run: self.run_async(s)
        return s

    def cancel(self, s: Session, username, reason="member_cancelled"):
        with s.lock:
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state in TERMINAL: return s
            self._to(s, "canceled", username, reason); self._audit(s, "browser_session_cancelled", reason)
        return s

    def revoke_approval(self, s: Session, username):
        with s.lock:
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            s.approval["revoked"] = True; self._audit(s, "browser_approval_revoked", s.task_id)
            if s.state in AGENT_STATES: self._to(s, "paused", username, "approval_revoked")
        return s

    def renew_approval(self, s: Session, username, ttl_s=APPROVAL_TTL_S):
        """Renewal extends TIME only: same plan hash, same steps, same site, same connection generation, never past the session's own
        end, at most 3 times. Anything broader needs a new task and a new approval."""
        with s.lock:
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state in TERMINAL: raise BrowserError("bad_transition", "That session has ended.", 409)
            if s.approval.get("revoked"): raise BrowserError("approval_revoked", "That approval was withdrawn; start a new task instead.", 409)
            if s.approval.get("scope") != s.binding.get("plan_hash") or plan_hash(s.task_id, s.goal, s.start_url, s.plan) != s.binding.get("plan_hash"):
                raise BrowserError("task_changed", "The task changed after you approved it; it can't be renewed.", 409)
            if s.approval.get("renewals", 0) >= 3: raise BrowserError("renewal_limit", "This approval was renewed 3 times; start a new task.", 409)
            s.approval["expires_at"] = min(time.time() + float(ttl_s), s.expires_at); s.approval["renewals"] = s.approval.get("renewals", 0) + 1
            self._audit(s, "browser_approval_renewed", f"until {int(s.approval['expires_at'])}")
            return s

    # ---- retention: deliberate, member-bound, privacy-aware (no recordings; masked shots expire unless kept for review)
    def retain(self, sid, tenant, username, days=7):
        days = max(1, min(int(days or 7), RETAIN_MAX_DAYS)); until = time.time() + days * 86400
        r = self.find(sid, tenant, username)
        if r is None: raise BrowserError("not_found", "No such browser session.", 404)
        if isinstance(r, Session):
            with r.lock:
                if r.state not in _ENDS: raise BrowserError("bad_transition", "Only an ended session can be kept for review.", 409)
                if r.artifacts_deleted: raise BrowserError("deleted", "This session's artifacts were already deleted.", 409)
                r.retained_until = until; self._to(r, "retained_for_review", username, f"kept_{days}d")
            return r.public()
        if r["state"] not in _ENDS or r["artifacts"].get("deleted"): raise BrowserError("bad_transition", "Only an ended session with artifacts can be kept for review.", 409)
        self._db_transition(sid, r["state"], "retained_for_review", username, f"kept_{days}d", retained_until=until)
        return self.find(sid, tenant, username)

    def delete_artifacts(self, sid, tenant, username, root: Path | None = None):
        """The member deletes this session's stored artifacts (masked shots, transcript) now. History rows (states only) stay."""
        r = self.find(sid, tenant, username)
        if r is None: raise BrowserError("not_found", "No such browser session.", 404)
        if isinstance(r, Session):
            if r.state not in TERMINAL: raise BrowserError("bad_transition", "Cancel the task first, then delete its artifacts.", 409)
            self._purge(r.artifacts); r.artifacts_deleted = True; r.shots = []
            if r.state == "retained_for_review": self._to(r, "expired", username, "deleted_by_member")
            else: self._persist(r)
            self._audit(r, "browser_artifacts_deleted", sid)
            return r.public()
        if not r["terminal"]: raise BrowserError("bad_transition", "That session hasn't ended yet.", 409)
        self._purge((root or root_dir()) / "sessions" / str(sid))
        db = _db_ensure(); db.x("UPDATE browser_sessions SET artifacts_deleted=1, updated=? WHERE id=?", (time.time(), str(sid)))
        if r["state"] == "retained_for_review": self._db_transition(sid, "retained_for_review", "expired", username, "deleted_by_member")
        return self.find(sid, tenant, username)

    @staticmethod
    def _purge(art: Path):
        import shutil
        if not re.fullmatch(r"[A-Za-z0-9]{8,40}", art.name or "") or art.parent.name != "sessions": return
        for sub in ("shots",):
            shutil.rmtree(art / sub, ignore_errors=True)
        for f in ("transcript.jsonl",):
            try: (art / f).unlink()
            except OSError: pass

    def _db_transition(self, sid, old, new, by, reason, retained_until=None):
        if new not in TRANSITIONS.get(old, set()): raise BrowserError("bad_transition", f"Can't go from {old} to {new}.", 409)
        db = _db_ensure(); now = time.time()
        if db.xn("UPDATE browser_sessions SET state=?, reason=?, updated=?, retained_until=COALESCE(?, retained_until) WHERE id=? AND state=?",
                 (new, reason, now, retained_until, str(sid), old)) != 1: raise BrowserError("bad_transition", "The session changed meanwhile.", 409)
        hn = (db.q("SELECT COALESCE(MAX(n),0) m FROM browser_session_history WHERE session_id=?", (str(sid),), one=True)["m"] or 0) + 1
        db.x("INSERT OR IGNORE INTO browser_session_history(session_id,n,at,from_state,to_state,by,reason) VALUES(?,?,?,?,?,?,?)", (str(sid), hn, now, old, new, by, reason))

    def _retention(self, s: Session):
        """Ended sessions: masked shots go after ARTIFACT_TTL_S unless kept; a kept session ends its review window by itself."""
        if s.state == "retained_for_review" and s.retained_until and time.time() > s.retained_until:
            self._purge(s.artifacts); s.artifacts_deleted = True; s.shots = []
            self._to(s, "expired", "system", "retention_ended")
        elif s.state in _ENDS and s.ended and not s.artifacts_deleted and time.time() - s.ended > ARTIFACT_TTL_S:
            self._purge(s.artifacts); s.artifacts_deleted = True; s.shots = []; self._persist(s)

    # ---- binding revalidation (every resume)
    def revalidate(self, s: Session):
        """-> (ok, reason, fatal). fatal=True -> failed; False -> paused (the member can fix it and hand back again)."""
        if plan_hash(s.task_id, s.goal, s.start_url, s.plan) != s.binding.get("plan_hash") or s.approval.get("scope") != s.binding.get("plan_hash"):
            return False, "task_changed", True
        if s.approval.get("revoked"): return False, "approval_revoked", True
        if time.time() > float(s.approval.get("expires_at") or 0): return False, "approval_expired", False
        cid = s.binding.get("connection_id")
        if cid:
            gen, st = s.ctx.copy().run(_conn_read, cid)
            if st in ("revoked", "refresh_failed"): return False, "connection_revoked", True
            if gen != s.binding.get("connection_gen"): return False, "connection_changed", True
        for chk in self.task_checkers:
            try:
                if not chk(s.task_id, s.tenant, s.username): return False, "task_not_active", True
            except Exception: return False, "task_check_failed", True
        if s.binding.get("account") and s.driver is not None:
            # after a sign-in, the page must show the account the task was approved for (safe observation: visible text only)
            try: obs = s.driver.observe()
            except Exception: obs = {}
            seen = (obs.get("text") or "") + " " + (obs.get("title") or "")
            if s.binding["account"].lower() not in seen.lower(): return False, "wrong_account", True
        for chk in self.account_checkers:
            try:
                if not chk(s): return False, "wrong_account", True
            except Exception: return False, "wrong_account", True
        return True, "", False

    # ---- the agent
    def run_async(self, s: Session):
        def go():
            try: self.run_agent(s)
            except Exception as e:   # a crashed agent thread never leaves the session "running"
                import traceback
                try: self._transcript(s, {"event": "agent_crash", "error": f"{type(e).__name__}: {str(e)[:200]}", "where": traceback.format_exc(limit=6)[-1500:]})
                except Exception: pass
                with s.lock:
                    if s.state not in TERMINAL:
                        try: self._to(s, "failed", "system", f"agent_error_{type(e).__name__}"[:60])
                        except BrowserError: pass
        th = threading.Thread(target=lambda: s.ctx.copy().run(go), name="member-browser-agent", daemon=True); th.start(); return th

    def run_agent(self, s: Session):
        """Execute the authorised plan from s.cursor until it finishes or a human is needed. Never restarts from step 0 on resume."""
        if not s.run_lock.acquire(blocking=False): return s.state
        s.agent_idle_at = 0.0
        try:
            n = 0
            while n < MAX_STEPS:
                n += 1
                with s.lock:
                    self._tick(s)
                    if s.state not in AGENT_STATES or s.controller != "agent": return s.state
                    if s.state == "resumed": self._to(s, "running", "agent", "continuing")
                    d = s.driver
                if d is None: return s.state
                self._heartbeat(s)
                kinds = self._detect(s, d)
                if kinds:
                    self._needs_human(s, d, kinds); return s.state
                if s.cursor >= len(s.plan) and s.planner is not None:
                    if not self._plan_next(s, d): return s.state
                if s.cursor >= len(s.plan):
                    self._finish(s, d); return s.state
                step = s.plan[s.cursor]
                if step.get("confirm") and not self._permitted(s, d, s.cursor):
                    self._ask_permission(s, d, step); return s.state
                effect = bool(step.get("confirm"))
                if effect:
                    s.inflight = {"step": s.cursor, "label": _step_label(step), "action_id": f"{s.id}:step{s.cursor}", "at": time.time()}
                    self._persist(s)   # durable BEFORE the effect: a crash now reads as outcome unknown, never as "not started"
                    self._emit(s, "action_started", f"Doing the step you approved: {_step_label(step)}", key=f"eff{s.cursor}", action_id=s.inflight["action_id"])
                try: ok = self._do(s, d, step)
                except BrowserError as e:
                    self._transcript(s, {"event": "step_refused" if e.code == "sensitive_field" else "step_error", "step": s.cursor, "do": step.get("do"), "code": e.code})
                    if e.code == "sensitive_field" and not effect:
                        self._needs_human(s, d, ["password"]); return s.state
                    prev = s.plan[s.cursor - 1] if s.cursor > 0 else {}
                    if (e.code == "control_unusable" and not effect and step.get("do") == "click" and prev.get("do") == "fill"
                            and hasattr(d, "agent_enter") and SEARCHY.search(_step_label(prev) + " " + _step_label(step))):
                        # t945u: live, OpenStreetMap's search 'Go' couldn't be pressed (covered); pressing Enter in the search box does the same
                        try:
                            d.agent_enter(prev["selector"])
                            self._emit(s, "milestone", f"Step {s.cursor + 1}: {_step_label(step)} didn't respond, so I pressed Enter in the search box", key=f"lbl{s.cursor}")
                            with s.lock:
                                if s.state in AGENT_STATES: s.cursor += 1; self._persist(s)
                            continue
                        except BrowserError: pass
                    if e.code == "control_unusable" and not effect and s.planner is not None and len(getattr(s, "step_notes", None) or []) < 3:
                        # t945u: a control that can't be pressed is a note for the planner (try another way), not the end of the task
                        notes = getattr(s, "step_notes", None)
                        if notes is None: notes = s.step_notes = []
                        notes.append(f"'{_step_label(step)}' didn't work ({e.msg}); try another way, e.g. open the link's address, or a search page address with the words in it")
                        self._emit(s, "milestone", f"Step {s.cursor + 1}: {_step_label(step)} didn't respond; trying another way", key=f"lbl{s.cursor}")
                        with s.lock:
                            if s.state in AGENT_STATES: s.cursor += 1; self._persist(s)
                        continue
                    with s.lock:
                        if s.state in AGENT_STATES: self._to(s, "failed", "agent", e.code)   # an in-flight effect is reported as unknown by _to
                        s.inflight = None; self._persist(s)
                    return s.state
                if effect:
                    inf = s.inflight; s.inflight = None
                    s.effects.append({"step": inf["step"], "label": inf["label"], "state": "submitted", "action_id": inf["action_id"]})
                    self._persist(s)
                    self._emit(s, "milestone", f"Submitted: {inf['label']}. Not confirmed yet; checking the result next.", key=f"sub{inf['step']}",
                               action_id=inf["action_id"], effect="submitted")
                if ok and step["do"] in VERIFY_STEPS: self._verify_effects(s, d, step)
                if ok:
                    with s.lock:
                        if s.state in AGENT_STATES: s.cursor += 1; self._persist(s)
                else:
                    kinds = self._detect(s, d)
                    if kinds: self._needs_human(s, d, kinds); return s.state
                    with s.lock:
                        if s.state in AGENT_STATES: self._to(s, "failed", "agent", f"step_{s.cursor}_not_met")
                    return s.state
            with s.lock:
                if s.state in AGENT_STATES: self._to(s, "failed", "agent", "step_budget")
            return s.state
        finally:
            s.agent_idle_at = time.time()   # _tick ends a session left in a working state with nobody driving it
            s.run_lock.release()

    def _plan_next(self, s, d) -> bool:
        """Ask the session's planner for one more step and append it to the plan (re-binding the plan hash, so an earlier go-ahead can
        never cover a step the planner adds later). False = stop here (the planner failed the session or asked for the member)."""
        try: nxt = s.planner(s, d)
        except BrowserError as e:
            with s.lock:
                if s.state in AGENT_STATES: self._to(s, "failed", "agent", e.code)
            return False
        except Exception as e:
            self._transcript(s, {"event": "planner_error", "error": f"{type(e).__name__}: {str(e)[:200]}"})
            with s.lock:
                if s.state in AGENT_STATES: self._to(s, "failed", "agent", f"planner_{type(e).__name__}"[:60])
            return False
        if not nxt: return True   # nothing more: the caller finishes the task
        try: step = _check_plan([nxt], s.runtime)[0]
        except BrowserError as e:
            self._transcript(s, {"event": "planner_bad_step", "code": e.code})
            with s.lock:
                if s.state in AGENT_STATES: self._to(s, "failed", "agent", "planner_bad_step")
            return False
        with s.lock:
            if s.state not in AGENT_STATES: return False
            s.plan.append(step); s.planned += 1
            s.binding["plan_hash"] = plan_hash(s.binding["task_id"], s.goal, s.start_url, s.plan)
            s.approval["scope"] = s.binding["plan_hash"]
            self._persist(s)
        return True

    def _permitted(self, s, d, i):
        p = s.permits.get(i)
        if not p or p.get("plan_hash") != s.binding.get("plan_hash"): return False
        try: host = urllib.parse.urlsplit(d.url()).netloc
        except Exception: host = ""
        return (p.get("host") or "") == host   # the go-ahead was for this site; a different site asks again

    def _ask_permission(self, s, d, step):
        host = ""
        try: host = urllib.parse.urlsplit(d.url()).netloc
        except Exception: pass
        label = _step_label(step)
        def go():
            from .. import notifications
            notifications.add(s.username, f"Approve the next step: {label}"[:140], href=f"#/agent?browser={s.id}", kind="browser_permission",
                              body=f"Your {s.runtime} task is waiting for your go-ahead before '{label}' on {host or s.start_host}. Open the pane to approve or cancel.")
        with s.lock:
            if s.state not in AGENT_STATES: return
            self._to(s, "permission_required", "agent", "confirm_step",
                     needs={"kinds": ["permission"], "step": s.cursor, "label": label, "host": host or s.start_host})
            _in_ctx(s, go)
        self._emit(s, "approval_requested", f"Waiting for your go-ahead before: {label} ({host or s.start_host}). Nothing is submitted until you approve.",
                   key=f"perm{s.cursor}h{len(s.history)}", source_seq=len(s.history))

    def _verify_effects(self, s, d, step):
        """A passing check (expected text / address / window title) after submitted steps is the evidence that confirms them."""
        try: obs = d.observe()
        except Exception: obs = {}
        s.last_obs = {"url": obs.get("url", ""), "title": obs.get("title", "")}
        ev = {"check": step["do"], "expected": (step.get("text") or step.get("contains") or "")[:80], "url": obs.get("url", ""), "title": obs.get("title", ""), "step": s.cursor}
        s.verified = ev
        for e in s.effects:
            if e["state"] == "submitted":
                e["state"] = "verified"
                self._emit(s, "outcome_verified", f"Confirmed on the page: {e['label']} (saw '{ev['expected']}').", key=f"ver{e['step']}",
                           action_id=e["action_id"], effect="verified", evidence=ev, final=False)
        self._persist(s)

    def _finish(self, s, d):
        with s.lock:
            if s.state not in AGENT_STATES: return
            obs = d.observe(); s.result = {"url": obs["url"], "title": obs["title"]}; s.last_obs = dict(s.result)
            pending = [e for e in s.effects if e["state"] != "verified"]
            if pending:
                s.summary = "The approved step ran, but the site did not confirm the result. Check the destination before trying again."
            if s.summary:   # launch-push: a chat web task ends with the planner's plain summary, in the timeline and as a notification
                s.result["summary"] = s.summary
                self._emit(s, "observation", s.summary[:600], key="summary")
                def _tell():
                    from .. import notifications
                    notifications.add(s.username, "Check the result of your web task" if pending else "Your web task paused" if getattr(s,"unfinished",None) else "Your web task finished", href=f"#/agent?browser={s.id}", kind="browser_done", body=s.summary[:600])
                _in_ctx(s, _tell)
            self._transcript(s, {"event": "done", "url": obs["url"], "title": obs["title"]})
            n = len(s.history) + 1
            if pending:
                self._emit(s, "outcome_unknown", "All steps ran, but nothing on the page confirmed: " + "; ".join(e["label"] for e in pending)
                           + ". Check it before doing it again.", key="final", final=True, source_seq=n,
                           action_id=pending[0]["action_id"], effect="unknown")
            elif getattr(s, "unfinished", None):   # t945u: a task the browser couldn't finish is never reported as "reached the expected end"
                self._emit(s, "outcome_unknown", f"Stopped before the task was finished ({s.unfinished}). Review the summary before continuing.",
                           key="final", final=True, source_seq=n, effect="unknown")
            else:
                ev = dict(s.verified or {}); ev.update({"steps": len(s.plan), "url": obs["url"], "title": obs["title"]})
                self._emit(s, "outcome_verified", f"Reached the expected end of the task after {len(s.plan)} steps: {obs['title'] or obs['url'] or s.start_host}.",
                           key="final", final=True, evidence=ev, source_seq=n)
            self._to(s, "completed", "agent", "task_done")

    def _detect(self, s, d):
        try: return d.detect()
        except BrowserError: return []

    def _do(self, s: Session, d, step) -> bool:
        do = step["do"]
        entry = {"event": "step", "step": s.cursor, "do": do}
        if do == "goto":
            d.goto(step["url"]); entry["url"] = _safe_url_for_log(step["url"])
            self._emit(s, "milestone", f"Opened {_safe_url_for_log(step['url'])}", key=f"goto{s.cursor}")
        elif do == "fill": d.agent_fill(step["selector"], step["value"]); entry["selector"] = step["selector"]
        elif do == "click": d.agent_click(step["selector"]); entry["selector"] = step["selector"]
        elif do == "type": d.agent_type(step["text"]); entry["chars"] = len(step["text"])
        elif do == "key": d.agent_key(step["key"]); entry["key"] = step["key"]
        elif do == "click_at": d.agent_click_at(step["x"], step["y"]); entry.update(x=step["x"], y=step["y"])
        elif do == "wait_url":
            ok = d.wait_url(step["contains"]); entry.update(contains=step["contains"], ok=ok)
            self._transcript(s, entry); return ok
        elif do in ("expect_text", "expect_title"):
            obs = d.observe(); hay = obs["title"] if do == "expect_title" else obs["text"]
            ok = step["text"].lower() in (hay or "").lower(); entry.update(text=step["text"][:80], ok=ok)
            self._transcript(s, entry)
            if ok: self._emit(s, "observation", f"Saw '{step['text'][:60]}' on {obs.get('title') or obs.get('url') or s.start_host}.", key=f"obs{s.cursor}")
            return ok
        elif do == "observe":
            obs = d.observe(); entry.update(url=obs["url"], title=obs["title"]); s.last_obs = {"url": obs["url"], "title": obs["title"]}
        if step.get("label") and not step.get("confirm") and do != "goto":
            self._emit(s, "milestone", f"Step {s.cursor + 1}: {step['label']}", key=f"lbl{s.cursor}")
        self._transcript(s, entry)
        if step.get("shot") or s.shoot_every: self._agent_shot(s, d, f"step{s.cursor}")
        return True

    def _needs_human(self, s: Session, d, kinds):
        """Pause for the member: masked agent screenshot, state login_required, one in-app notification."""
        host = ""
        try: host = urllib.parse.urlsplit(d.url()).netloc
        except Exception: pass
        shot = self._agent_shot(s, d, "needs_you")
        with s.lock:
            if s.state not in AGENT_STATES: return
            self._to(s, "login_required", "agent", ",".join(kinds),
                     needs={"kinds": list(kinds), "host": host or s.start_host, "shot": shot})
            self._notify(s, kinds, host)   # under the session lock: anyone who sees login_required also finds the notification
        words = {"password": "a sign-in", "otp": "a one-time code", "captcha": "a CAPTCHA check", "two_factor": "a 2-step verification"}
        what = ", ".join(words.get(k, k) for k in kinds) or "a verification"
        self._emit(s, "intervention_needed", f"{host or s.start_host} is asking for {what}. Take control in the pane, do it yourself, then hand back. "
                   "The assistant never types passwords or codes.", key=f"need{len(s.history)}", source_seq=len(s.history))
        self._transcript(s, {"event": "needs_human", "kinds": list(kinds), "host": host, "step": s.cursor})

    def _notify(self, s: Session, kinds, host):
        words = {"password": "a sign-in", "otp": "a one-time code", "captcha": "a CAPTCHA check", "two_factor": "a 2-step verification"}
        what = ", ".join(words.get(k, k) for k in kinds) or "a verification"
        def go():
            from .. import notifications
            notifications.add(s.username, f"Your browser needs you: {what}", href=f"#/agent?browser={s.id}", kind="browser_handoff",
                              body=f"{host or 'The site'} is asking for {what}. Open the browser pane, press Take control, do it yourself, then press Hand back. "
                                   "The assistant never types passwords or codes.")
        try: s.ctx.copy().run(go)
        except Exception: pass

    def _agent_shot(self, s: Session, d, label):
        """A masked screenshot saved as an agent artifact. Never taken while the student controls the browser."""
        if s.state == "student_control": return None
        try: png = d.masked_png()
        except Exception: return None
        name = f"{len(s.shots):03d}_{re.sub(r'[^a-z0-9_]', '', label)[:20]}.png"
        (s.artifacts / "shots").mkdir(parents=True, exist_ok=True)
        (s.artifacts / "shots" / name).write_bytes(png); s.shots.append(name)
        if s.on_shot is not None:
            try: s.on_shot(s, name, png)
            except Exception: pass
        return name

    def _transcript(self, s: Session, entry):
        entry = {"at": round(time.time(), 3), **entry}
        try:
            with open(s.artifacts / "transcript.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(entry, default=str) + "\n")
        except OSError: pass

    def agent_context(self, s: Session) -> dict:
        """What a model would be given about this browser (prompt payload): state, step, visible text and fields WITHOUT values."""
        if s.state == "student_control": return {"state": s.state, "note": "The member is in control; the page is not visible to the assistant right now."}
        obs = s.driver.observe() if s.driver is not None else {}
        return {"state": s.state, "task": s.goal, "step": s.cursor, "steps": len(s.plan), "page": obs, "runtime": s.runtime,
                "needs_you": {k: v for k, v in (s.needs or {}).items() if k != "shot"} or None}

    def agent_step(self, s: Session, step: dict) -> dict:
        """One extra agent action (chat tool path). Only while the agent controls the browser; consequential steps are not allowed here."""
        step = _check_plan([step], s.runtime)[0]
        if step.get("confirm"): raise BrowserError("needs_plan", "A consequential step must be part of an approved plan.", 409)
        with s.lock:
            self._tick(s)
            if s.state not in AGENT_STATES or s.controller != "agent": raise BrowserError("not_in_control", f"The assistant doesn't control the browser now ({s.state}).", 409)
        kinds = self._detect(s, s.driver)
        if kinds: self._needs_human(s, s.driver, kinds); return {"state": s.state, "needs_you": kinds}
        ok = self._do(s, s.driver, step)
        return {"state": s.state, "ok": ok, "page": s.driver.observe()}

    def _audit(self, s, action, detail=""):
        def go():
            from .. import db
            db.audit(s.username, action, f"browser:{s.id}", str(detail)[:200])
        try: s.ctx.copy().run(go)
        except Exception: pass

    def reset(self):
        """Tests: close every live browser and forget all sessions."""
        for s in self.all():
            try: self._close(s)
            except Exception: pass
        with self._lock: self._s.clear()


def _conn_read(cid):
    """(generation, state) through connections' public functions; read-only."""
    from .. import connections
    return connections.generation(cid), connections.connection_state(cid)


STEP_KEYS = {"goto": ("url",), "fill": ("selector", "value"), "click": ("selector",), "wait_url": ("contains",), "expect_text": ("text",), "observe": ()}
DESKTOP_STEP_KEYS = {"type": ("text",), "key": ("key",), "click_at": (), "expect_title": ("text",), "observe": ()}
VERIFY_STEPS = ("wait_url", "expect_text", "expect_title")
def _check_plan(plan, runtime="browser"):
    keys = DESKTOP_STEP_KEYS if runtime == "desktop" else STEP_KEYS
    if not isinstance(plan, list) or len(plan) > MAX_STEPS: raise BrowserError("bad_plan", f"A task plan is a list of at most {MAX_STEPS} steps.", 400)
    out = []
    for st in plan:
        if not isinstance(st, dict) or st.get("do") not in keys:
            raise BrowserError("bad_plan", "Each step needs do: " + " | ".join(keys) + ".", 400)
        for k in keys[st["do"]]:
            if not isinstance(st.get(k), str) or not st[k] or len(st[k]) > 2000: raise BrowserError("bad_plan", f"Step '{st['do']}' needs {k}.", 400)
        if st["do"] == "goto": guard(st["url"])
        o = {k: st[k] for k in ("do", *keys[st["do"]]) if k in st}
        if st["do"] == "click_at":
            try: x, y = float(st.get("x")), float(st.get("y"))
            except (TypeError, ValueError): raise BrowserError("bad_plan", "Step 'click_at' needs x and y.", 400)
            if not (0 <= x <= VIEWPORT[0] and 0 <= y <= VIEWPORT[1]): raise BrowserError("bad_plan", "click_at is outside the screen.", 400)
            o["x"], o["y"] = x, y
        if st.get("shot"): o["shot"] = True
        if st.get("confirm"): o["confirm"] = True      # a consequential step (submit, send, pay...): waits for the member's go-ahead
        if isinstance(st.get("label"), str) and st["label"].strip(): o["label"] = st["label"].strip()[:120]
        out.append(o)
    return out


MANAGER = Manager()
