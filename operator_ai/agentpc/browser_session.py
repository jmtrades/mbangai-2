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

Limits stated honestly: the live browser lives in the process that started it (the registry is in memory), so a multi-worker deploy
needs sticky routing for /api/browser/*; a server restart ends live sessions (their saved state reads `expired`)."""
from __future__ import annotations
import concurrent.futures, contextvars, hashlib, hmac, json, os, queue, re, secrets, threading, time, urllib.parse
from pathlib import Path

STATES = ("running", "login_required", "paused", "student_control", "handback", "resumed", "completed", "canceled", "expired", "failed")
TERMINAL = frozenset({"completed", "canceled", "expired", "failed"})
TRANSITIONS = {
    "running": {"login_required", "paused", "student_control", "completed", "canceled", "expired", "failed"},
    "login_required": {"student_control", "paused", "canceled", "expired", "failed"},
    "student_control": {"handback", "paused", "canceled", "expired", "failed"},
    "handback": {"resumed", "paused", "canceled", "expired", "failed"},
    "resumed": {"running", "login_required", "student_control", "paused", "completed", "canceled", "expired", "failed"},
    "paused": {"student_control", "handback", "canceled", "expired", "failed"},
    "completed": set(), "canceled": set(), "expired": set(), "failed": set(),
}
CONTROLLER = {"running": "agent", "resumed": "agent", "student_control": "student"}   # every other state: nobody controls
AGENT_STATES = ("running", "resumed")
TAKE_FROM = ("running", "resumed", "login_required", "paused")

LEASE_S = float(os.environ.get("OPERATOR_BROWSER_LEASE_S", "45"))
SESSION_TTL_S = float(os.environ.get("OPERATOR_BROWSER_SESSION_TTL_S", "1800"))
HANDOFF_WAIT_S = float(os.environ.get("OPERATOR_BROWSER_HANDOFF_WAIT_S", "900"))
APPROVAL_TTL_S = float(os.environ.get("OPERATOR_BROWSER_APPROVAL_TTL_S", "3600"))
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
    if sch in BLOCKED_SCHEMES or sch not in ("http", "https"): raise BrowserError("blocked_url", "Only public http(s) web pages open in the member browser.", 400)
    try: bs.guard_url(raw)
    except bs.BrowseError as e: raise BrowserError("blocked_url", str(e), 400)
    return raw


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
        self.channel = None; self.blocked: list[str] = []; self.errors: list[str] = []; self.closed = False
        self._th = threading.Thread(target=self._loop, name="member-browser", daemon=True); self._th.start()
        if not self._ready.wait(start_timeout): raise DriverUnavailable("The browser didn't start in time.")
        if self._err: raise DriverUnavailable(self._err)

    def _launch(self, pw):
        errs = []
        args = ["--disable-extensions", "--no-first-run", "--disable-sync", "--mute-audio", "--disable-background-networking",
                "--disable-features=PasswordManagerOnboarding,AutofillServerCommunication,Translate", "--password-store=basic"]
        for ch in _channels():
            try:
                kw = dict(headless=True, viewport={"width": self.viewport[0], "height": self.viewport[1]}, accept_downloads=False,
                          service_workers="block", permissions=[], args=args)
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
            self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
            for extra in self.ctx.pages[1:]:
                try: extra.close()
                except Exception: pass
        except Exception as e:
            self._err = f"The member browser can't start on this host: {str(e).splitlines()[0][:300]}"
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
        for f in (lambda: self.ctx.close(), lambda: pw.stop(), lambda: _no_session_restore(self.profile)):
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

    def call(self, fn, timeout=40):
        if self.closed: raise BrowserError("closed", "The browser is closed.", 410)
        fut = concurrent.futures.Future(); self._q.put((fn, fut))
        try: return fut.result(timeout)
        except concurrent.futures.TimeoutError: raise BrowserError("timeout", "The page didn't answer in time.", 504)

    def close(self):
        if self.closed: return
        self.closed = True; self._q.put(None); self._th.join(15)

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
            kinds = set(d.page.evaluate(_DETECT_JS, SENSITIVE_CSS))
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
            text = p.evaluate("() => (document.body && document.body.innerText) || ''")[:8000]
            return {"url": _safe_url_for_log(p.url), "title": (p.title() or "")[:200], "text": re.sub(r"\n\s*\n+", "\n", text).strip(),
                    "fields": p.evaluate(_FIELDS_JS, SENSITIVE_CSS)}
        return self.call(f)
    def masked_png(self):
        """Agent-visible screenshot: every sensitive input and CAPTCHA widget is painted over (mask=) before the pixels leave the browser."""
        def f(d):
            p = d.page
            return p.screenshot(type="png", mask=[p.locator(SENSITIVE_CSS)], mask_color="#FF00FF", animations="disabled", caret="hide")
        return self.call(f)
    def student_jpeg(self):
        return self.call(lambda d: d.page.screenshot(type="jpeg", quality=60, animations="disabled"))
    def focused_sensitive(self):
        return bool(self.call(lambda d: d.page.evaluate(_FOCUS_SENSITIVE_JS, SENSITIVE_CSS)))
    def agent_fill(self, selector, value):
        def f(d):
            loc = d.page.locator(selector).first
            if loc.evaluate(_SENSITIVE_EL_JS, SENSITIVE_CSS):
                raise BrowserError("sensitive_field", "That field is for a password, code or verification: only the member types there.", 403)
            loc.fill(str(value)[:MAX_TYPE])
        return self.call(f)
    def agent_click(self, selector):
        def f(d):
            loc = d.page.locator(selector).first
            if loc.evaluate(_SENSITIVE_EL_JS, SENSITIVE_CSS):
                raise BrowserError("sensitive_field", "That control is part of a sign-in check: only the member uses it.", 403)
            loc.click()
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
        "native_desktop_apps": {"state": "unsupported", "why": "only web pages run here; there is no native desktop or app launcher"},
        "internal_addresses": {"state": "unsupported", "why": "private, loopback and metadata addresses and browser-internal pages are refused (SSRF guard on every request)"},
        "multi_worker": {"state": "unsupported", "why": "a live session lives in the process that started it; a multi-worker deploy needs sticky routing for /api/browser"},
    }


# ------------------------------------------------------------------ the session
def _h(tok): return hashlib.sha256(tok.encode()).hexdigest()

class Session:
    def __init__(self, sid, tenant, username, mkey, task_id, goal, start_url, plan, binding, approval, artifacts: Path, profile: Path, ttl_s, ctx):
        self.id, self.tenant, self.username, self.mkey = sid, tenant, username, mkey
        self.task_id, self.goal, self.start_url, self.plan = task_id, goal, start_url, plan
        self.binding, self.approval = binding, approval
        self.artifacts, self.profile = artifacts, profile
        self.state, self.reason, self.controller = "running", "", "agent"
        self.cursor = 0; self.created = time.time(); self.expires_at = self.created + ttl_s; self.since = self.created
        self.lease_hash = None; self.lease_expires = 0.0; self.lease_n = 0
        self.history: list[dict] = []; self.needs: dict | None = None; self.driver = None; self.ctx = ctx
        self.lock = threading.RLock(); self.run_lock = threading.Lock(); self.inputs = 0; self.result = None; self.shots: list[str] = []

    def public(self) -> dict:
        """What the member's own UI sees. No lease token, no field values, no profile path."""
        return {"id": self.id, "state": self.state, "reason": self.reason, "controller": self.controller, "task_id": self.task_id, "goal": self.goal,
                "start_host": urllib.parse.urlsplit(self.start_url).netloc, "step": self.cursor, "steps": len(self.plan), "needs_you": self.needs,
                "created": self.created, "expires_at": self.expires_at, "lease_expires": self.lease_expires if self.controller == "student" else None,
                "approval": {"expires_at": self.approval.get("expires_at"), "revoked": bool(self.approval.get("revoked"))},
                "connection": self.binding.get("connection_id"), "result": self.result, "terminal": self.state in TERMINAL,
                "history": [{k: h[k] for k in ("at", "from", "to", "by", "reason")} for h in self.history[-20:]]}


def plan_hash(task_id, goal, start_url, plan):
    return hashlib.sha256(json.dumps([task_id, goal, start_url, plan], sort_keys=True, default=str).encode()).hexdigest()


class Manager:
    def __init__(self):
        self._s: dict[str, Session] = {}; self._lock = threading.RLock(); self.driver_factory = PlaywrightDriver
        self.task_checkers: list = []; self._reaper = None

    # ---- lookup with ownership (never reveals another member's session: 404 for both "missing" and "not yours")
    def get(self, sid, tenant, username) -> Session:
        with self._lock: s = self._s.get(str(sid or ""))
        if not s or s.tenant != tenant or s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
        self._tick(s); return s

    def current(self, tenant, username):
        with self._lock: xs = [s for s in self._s.values() if s.tenant == tenant and s.username == username]
        for s in xs: self._tick(s)
        live = [s for s in xs if s.state not in TERMINAL]
        return (live or sorted(xs, key=lambda s: s.created))[-1] if (live or xs) else None

    def all(self):
        with self._lock: return list(self._s.values())

    # ---- start
    def start(self, user, tenant, *, start_url, plan=None, goal="", task_id=None, connection_id=None, approval_ttl_s=APPROVAL_TTL_S,
              ttl_s=SESSION_TTL_S, root: Path | None = None, run=True) -> Session:
        username = (user or {}).get("username") or ""
        if not username: raise BrowserError("no_member", "Sign in first.", 401)
        start_url = guard(start_url)
        plan = _check_plan(plan or [])
        with self._lock:
            for s in self._s.values():
                if s.tenant == tenant and s.username == username: self._tick(s)
            if any(s.tenant == tenant and s.username == username and s.state not in TERMINAL for s in self._s.values()):
                raise BrowserError("busy", "Your browser is already working on a task. Cancel it or hand it back first.", 409)
        mkey = member_key(tenant, username)
        root = root or root_dir()
        sid = secrets.token_urlsafe(12).replace("-", "a").replace("_", "b")
        art = root / "sessions" / sid; (art / "shots").mkdir(parents=True, exist_ok=True)
        prof = profile_dir(root, mkey)
        binding = {"task_id": str(task_id or f"browser-{sid}"), "connection_id": connection_id, "connection_gen": None, "plan_hash": None}
        if connection_id:
            gen, st = _conn_read(connection_id)
            if st in ("revoked", "refresh_failed", "not_configured"): raise BrowserError("connection_unavailable", f"The {connection_id} connection isn't connected ({st}).", 409)
            binding["connection_gen"] = gen
        binding["plan_hash"] = plan_hash(binding["task_id"], goal, start_url, plan)
        approval = {"id": secrets.token_hex(8), "by": username, "at": time.time(), "expires_at": time.time() + approval_ttl_s, "revoked": False,
                    "scope": binding["plan_hash"]}
        s = Session(sid, tenant, username, mkey, binding["task_id"], str(goal or "")[:300], start_url, plan, binding, approval, art, prof, ttl_s,
                    contextvars.copy_context())
        s.driver = self.driver_factory(prof)   # raises DriverUnavailable with the exact reason when no browser can start
        ch = getattr(s.driver, "channel", None)
        if ch and isinstance(s.driver, PlaywrightDriver):   # a real launch just succeeded: the capability flag says so from now on
            _PROBE.update({"t": time.time(), "v": {"state": "available", "why": f"headless {ch} via Playwright, per-member persistent profile", "channel": ch}})
        with self._lock: self._s[sid] = s
        self._record(s, None, "running", "agent", "started")
        self._audit(s, "browser_session_started", _safe_url_for_log(start_url))
        self._start_reaper()
        if run: self.run_async(s)
        return s

    # ---- transitions
    def _to(self, s: Session, new, by, reason=""):
        with s.lock:
            old = s.state
            if new not in TRANSITIONS.get(old, set()):
                raise BrowserError("bad_transition", f"Can't go from {old} to {new}.", 409)
            s.state, s.reason, s.since = new, str(reason or "")[:200], time.time()
            s.controller = CONTROLLER.get(new)
            if s.controller != "student": s.lease_hash, s.lease_expires = None, 0.0
            if new not in ("login_required", "student_control", "paused"): s.needs = None   # the sign-in request stays visible until hand-back
            self._record(s, old, new, by, reason)
        if new in TERMINAL: self._close(s)
        return s

    def _record(self, s, old, new, by, reason):
        s.history.append({"at": time.time(), "from": old, "to": new, "by": by, "reason": str(reason or "")[:200]})
        try:
            (s.artifacts / "state.json").write_text(json.dumps({"id": s.id, "state": s.state, "reason": s.reason, "task_id": s.task_id, "step": s.cursor,
                                                                "steps": len(s.plan), "history": s.history[-50:]}, default=str), encoding="utf-8")
        except Exception: pass

    def _close(self, s):
        d, s.driver = s.driver, None
        if d is not None:
            try: d.close()
            except Exception: pass

    def _tick(self, s: Session):
        """Lazy clock: session expiry, a stale student lease (-> paused, never the agent) and an unanswered sign-in request."""
        now = time.time()
        with s.lock:
            if s.state in TERMINAL: return
            if now >= s.expires_at:
                self._to(s, "expired", "system", "session_expired"); self._audit(s, "browser_session_expired", "ttl"); return
            if s.state == "student_control" and s.lease_expires and now > s.lease_expires:
                self._to(s, "paused", "system", "student_disconnected")
                self._audit(s, "browser_lease_lapsed", "paused"); return
            if s.state == "login_required" and now - s.since > HANDOFF_WAIT_S:
                self._to(s, "expired", "system", "handoff_timeout"); self._audit(s, "browser_handoff_timeout", "expired")

    def sweep(self):
        for s in self.all(): self._tick(s)

    def _start_reaper(self):
        if self._reaper and self._reaper.is_alive(): return
        def loop():
            while True:
                time.sleep(5)
                try: self.sweep()
                except Exception: pass
        self._reaper = threading.Thread(target=loop, name="member-browser-reaper", daemon=True); self._reaper.start()

    # ---- student control
    def take_control(self, s: Session, username) -> str:
        """Student takes the wheel. Returns the lease token (shown once; only its hash is kept)."""
        with s.lock:
            self._tick(s)
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state == "student_control": raise BrowserError("already_controlled", "You already have control in another window. Use Reconnect there or here.", 409)
            if s.state not in TAKE_FROM: raise BrowserError("bad_transition", f"Can't take control while the session is {s.state}.", 409)
            self._to(s, "student_control", username, "take_control")
            return self._new_lease(s)

    def reconnect(self, s: Session, username) -> str:
        """Same member, new window (reload): the session is the same, the lease rotates so only the newest window controls."""
        with s.lock:
            self._tick(s)
            if s.state == "student_control":
                self._record(s, s.state, s.state, username, "reconnect")
                return self._new_lease(s)
            if s.state == "paused" or s.state in TAKE_FROM: return self.take_control(s, username)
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

    def student_frame(self, s: Session, lease) -> bytes:
        """Live view for the controlling student: rendered in memory, never written anywhere, never given to the agent."""
        with s.lock:
            self._check_lease(s, lease)
            s.lease_expires = time.time() + LEASE_S
            if s.driver is None: raise BrowserError("closed", "The browser is closed.", 410)
            return s.driver.student_jpeg()

    def view_frame(self, s: Session) -> bytes:
        """The member's watch view while the agent works or waits: the masked agent view (PNG), not stored."""
        with s.lock:
            self._tick(s)
            if s.state == "student_control": raise BrowserError("not_in_control", "Use your control window's lease to see the live page.", 409)
            if s.driver is None: raise BrowserError("closed", "The browser is closed.", 410)
            return s.driver.masked_png()

    def handback(self, s: Session, username, lease=None, run=True):
        """Student presses Hand back: revalidate the task binding; on success the agent resumes the SAME task from the CURRENT page."""
        with s.lock:
            self._tick(s)
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.state == "student_control": self._check_lease(s, lease)
            elif s.state != "paused": raise BrowserError("bad_transition", f"Nothing to hand back (the session is {s.state}).", 409)
            self._to(s, "handback", username, "hand_back")
            ok, why, fatal = self.revalidate(s)
            if not ok:
                self._to(s, "failed" if fatal else "paused", "system", why)
                self._audit(s, "browser_resume_refused", why)
                return s
            self._to(s, "resumed", "system", "binding_ok")
            self._audit(s, "browser_resumed", f"step {s.cursor}/{len(s.plan)}")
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
        with s.lock:
            if s.username != username: raise BrowserError("not_found", "No such browser session.", 404)
            if s.approval.get("revoked"): raise BrowserError("approval_revoked", "That approval was withdrawn; start a new task instead.", 409)
            s.approval["expires_at"] = time.time() + ttl_s; return s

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
        return True, "", False

    # ---- the agent
    def run_async(self, s: Session):
        th = threading.Thread(target=lambda: s.ctx.copy().run(self.run_agent, s), name="member-browser-agent", daemon=True); th.start(); return th

    def run_agent(self, s: Session):
        """Execute the authorised plan from s.cursor until it finishes or a human is needed. Never restarts from step 0 on resume."""
        if not s.run_lock.acquire(blocking=False): return s.state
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
                kinds = self._detect(s, d)
                if kinds:
                    self._needs_human(s, d, kinds); return s.state
                if s.cursor >= len(s.plan):
                    with s.lock:
                        if s.state in AGENT_STATES:
                            obs = d.observe(); s.result = {"url": obs["url"], "title": obs["title"]}
                            self._transcript(s, {"event": "done", "url": obs["url"], "title": obs["title"]})
                            self._to(s, "completed", "agent", "task_done")
                    return s.state
                step = s.plan[s.cursor]
                try: ok = self._do(s, d, step)
                except BrowserError as e:
                    self._transcript(s, {"event": "step_refused" if e.code == "sensitive_field" else "step_error", "step": s.cursor, "do": step.get("do"), "code": e.code})
                    if e.code == "sensitive_field":
                        self._needs_human(s, d, ["password"]); return s.state
                    with s.lock:
                        if s.state in AGENT_STATES: self._to(s, "failed", "agent", e.code)
                    return s.state
                if ok:
                    with s.lock:
                        if s.state in AGENT_STATES: s.cursor += 1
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
            s.run_lock.release()

    def _detect(self, s, d):
        try: return d.detect()
        except BrowserError: return []

    def _do(self, s: Session, d, step) -> bool:
        do = step["do"]
        entry = {"event": "step", "step": s.cursor, "do": do}
        if do == "goto": d.goto(step["url"]); entry["url"] = _safe_url_for_log(step["url"])
        elif do == "fill": d.agent_fill(step["selector"], step["value"]); entry["selector"] = step["selector"]
        elif do == "click": d.agent_click(step["selector"]); entry["selector"] = step["selector"]
        elif do == "wait_url":
            ok = d.wait_url(step["contains"]); entry.update(contains=step["contains"], ok=ok)
            self._transcript(s, entry); return ok
        elif do == "expect_text":
            obs = d.observe(); ok = step["text"].lower() in obs["text"].lower(); entry.update(text=step["text"][:80], ok=ok)
            self._transcript(s, entry); return ok
        elif do == "observe":
            obs = d.observe(); entry.update(url=obs["url"], title=obs["title"])
        self._transcript(s, entry)
        if step.get("shot"): self._agent_shot(s, d, f"step{s.cursor}")
        return True

    def _needs_human(self, s: Session, d, kinds):
        """Pause for the member: masked agent screenshot, state login_required, one in-app notification."""
        host = ""
        try: host = urllib.parse.urlsplit(d.url()).netloc
        except Exception: pass
        shot = self._agent_shot(s, d, "needs_you")
        with s.lock:
            if s.state not in AGENT_STATES: return
            self._to(s, "login_required", "agent", ",".join(kinds))
            s.needs = {"kinds": list(kinds), "host": host, "since": s.since, "shot": shot}
        self._transcript(s, {"event": "needs_human", "kinds": list(kinds), "host": host, "step": s.cursor})
        self._notify(s, kinds, host)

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
        except BrowserError: return None
        name = f"{len(s.shots):03d}_{re.sub(r'[^a-z0-9_]', '', label)[:20]}.png"
        (s.artifacts / "shots" / name).write_bytes(png); s.shots.append(name)
        return name

    def _transcript(self, s: Session, entry):
        entry = {"at": round(time.time(), 3), **entry}
        with open(s.artifacts / "transcript.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(entry, default=str) + "\n")

    def agent_context(self, s: Session) -> dict:
        """What a model would be given about this browser (prompt payload): state, step, visible text and fields WITHOUT values."""
        if s.state == "student_control": return {"state": s.state, "note": "The member is in control; the page is not visible to the assistant right now."}
        obs = s.driver.observe() if s.driver is not None else {}
        return {"state": s.state, "task": s.goal, "step": s.cursor, "steps": len(s.plan), "page": obs,
                "needs_you": {k: v for k, v in (s.needs or {}).items() if k != "shot"} or None}

    def agent_step(self, s: Session, step: dict) -> dict:
        """One extra agent action (chat tool path). Only while the agent controls the browser."""
        step = _check_plan([step])[0]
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
def _check_plan(plan):
    if not isinstance(plan, list) or len(plan) > MAX_STEPS: raise BrowserError("bad_plan", f"A task plan is a list of at most {MAX_STEPS} steps.", 400)
    out = []
    for st in plan:
        if not isinstance(st, dict) or st.get("do") not in STEP_KEYS: raise BrowserError("bad_plan", "Each step needs do: goto | fill | click | wait_url | expect_text | observe.", 400)
        for k in STEP_KEYS[st["do"]]:
            if not isinstance(st.get(k), str) or not st[k] or len(st[k]) > 2000: raise BrowserError("bad_plan", f"Step '{st['do']}' needs {k}.", 400)
        if st["do"] == "goto": guard(st["url"])
        out.append({k: st[k] for k in ("do", "shot", *STEP_KEYS[st["do"]]) if k in st})
    return out


MANAGER = Manager()
