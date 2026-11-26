"""Package 39 / addendum section 9: the member's own Linux DESKTOP runtime (one X display per member session).

What it is: a per-session virtual X server (Xvfb, `-nolisten tcp`, its own MIT-MAGIC-COOKIE in a private XAUTHORITY file), ONE
allow-listed desktop application started on that display (no window manager: the app's window is sized to the screen with
xdotool), real input through the XTEST extension (`xdotool mousemove/click/type/key`), and real frames captured from the X server
(`xwd -root`, parsed here into pixels; `ffmpeg -f x11grab` as the alternative grabber). The processes run in their own session /
process group with rlimits (address space, CPU seconds, open files, file size, no core dumps), a private temporary HOME and a scrubbed
environment, and are killed as a group when the session ends or the supervisor sees one of them exit (runtime_terminated).

What it is not: on a host without these binaries (Windows, macOS, a Linux box without the packages) the runtime reports
`unsupported` with the exact missing binaries and refuses to start. Nothing here ever draws a fake desktop. Namespace/cgroup isolation
through the root launcher (operator_ai/agentpc/sbin) is NOT wired for desktop sessions yet: the capability says so (see
docs/MEMBER_COMPUTER_RUNTIME.md for the deployment contract and how Builder verifies it on the Linux host).

Privacy on the desktop: there is no DOM, so sensitive input can't be masked field by field. Instead, while the focused window's title
looks like a sign-in / password / unlock / verification prompt, the agent's view is a solid mask (no pixels at all), the agent may not
type, and the session asks the member to take over. Student-control frames go to the controlling student only and are never stored."""
from __future__ import annotations
import io, json, os, re, secrets, shutil, signal, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

VIEWPORT = (1280, 800)
DEFAULT_APPS = {"editor": ["mousepad"], "calculator": ["galculator"]}
BIN_ROLES = (("display_server", ("Xvfb",)), ("display_auth", ("xauth",)), ("input", ("xdotool",)))
CAPTURE = (("xwd",), ("ffmpeg",))     # either grabber works; xwd is preferred (frames parsed here, no ImageMagick needed)
SENSITIVE_TITLE = re.compile(r"pass(word|phrase|code)|sign[ -]?in|log[ -]?in|authenticat|unlock|keyring|2fa|two[- ]factor|verification code|one[- ]time|otp|pin entry|credential", re.I)
DEB_PACKAGES = ("xvfb", "xauth", "xdotool", "x11-apps", "ffmpeg", "mousepad", "galculator")   # x11-apps provides xwd
KEYS_OK = re.compile(r"^(?:Return|Enter|Tab|shift\+Tab|BackSpace|Backspace|Delete|Escape|Up|Down|Left|Right|Home|End|Prior|Next|space|Space|ctrl\+a|ctrl\+s|ctrl\+z|.)$")
_KEYMAP = {"Enter": "Return", "Backspace": "BackSpace", "Space": "space", "ArrowUp": "Up", "ArrowDown": "Down", "ArrowLeft": "Left", "ArrowRight": "Right",
           "PageUp": "Prior", "PageDown": "Next", "Shift+Tab": "shift+Tab", "Control+a": "ctrl+a", "Control+A": "ctrl+a"}


def apps() -> dict:
    """Allow-listed desktop apps {name: argv}. OPERATOR_DESKTOP_APPS may replace the list (JSON); a shell is never allowed."""
    raw = os.environ.get("OPERATOR_DESKTOP_APPS")
    if raw:
        try:
            d = json.loads(raw)
            ok = {str(k)[:30]: [str(a) for a in v][:8] for k, v in d.items() if isinstance(v, list) and v}
            return {k: v for k, v in ok.items() if os.path.basename(v[0]) not in ("sh", "bash", "dash", "zsh", "xterm", "x-terminal-emulator", "gnome-terminal", "python3", "python")}
        except Exception: pass
    return dict(DEFAULT_APPS)


def probe(which=shutil.which, platform=None) -> dict:
    """Exact dependency detection. {state, why, missing[], capture, apps{name: available}, packages}. Launches nothing."""
    plat = platform or sys.platform
    missing = [b for _, bins in BIN_ROLES for b in bins if not which(b)]
    cap = next(("+".join(c) for c in CAPTURE if all(which(b) for b in c)), None)
    if cap is None: missing.append("xwd|ffmpeg")
    ap = {k: bool(which(v[0])) for k, v in apps().items()}
    if not any(ap.values()): missing.append("|".join(v[0] for v in apps().values()) + " (no allow-listed desktop app installed)")
    linux = plat.startswith("linux")
    if not linux:
        why = f"{plat} has no X11 display server for a per-member virtual desktop; the Linux desktop runtime needs: " + ", ".join(missing or ["(binaries present but not Linux)"])
        return {"state": "unsupported", "why": why, "missing": missing, "capture": cap, "apps": ap, "platform": plat, "packages": list(DEB_PACKAGES)}
    if missing:
        return {"state": "unsupported", "why": "missing on this Linux host: " + ", ".join(missing) + " (apt-get install " + " ".join(DEB_PACKAGES) + ")",
                "missing": missing, "capture": cap, "apps": ap, "platform": plat, "packages": list(DEB_PACKAGES)}
    return {"state": "unverified", "why": f"Xvfb + xdotool + {cap} present; verified only after tests/test_member_computer_lifecycle.py::test_linux_desktop_real "
            "has run on this host (OPERATOR_DESKTOP_REAL=1)", "missing": [], "capture": cap, "apps": ap, "platform": plat, "packages": list(DEB_PACKAGES)}


# ------------------------------------------------------------------ frames: XWD (X Window Dump) -> RGB pixels, no ImageMagick
def parse_xwd(data: bytes):
    """Decode an XWD file (ZPixmap, 24/32 bits per pixel, either byte order) into a PIL RGB image."""
    from PIL import Image
    if len(data) < 100: raise ValueError("not an XWD dump")
    f = struct.unpack(">25I", data[:100])
    header_size, version, fmt, _depth, width, height = f[0], f[1], f[2], f[3], f[4], f[5]
    byte_order, bpp, bpl, ncolors = f[7], f[11], f[12], f[19]
    rmask, gmask, bmask = f[14], f[15], f[16]
    if version != 7 or fmt != 2 or bpp not in (24, 32) or not (0 < width <= 8192 and 0 < height <= 8192): raise ValueError("unsupported XWD layout")
    off = header_size + ncolors * 12
    px = data[off:off + bpl * height]
    if len(px) < bpl * height: raise ValueError("truncated XWD")
    step = bpp // 8
    shift = lambda m: (m & -m).bit_length() - 1
    rs, gs, bs = shift(rmask), shift(gmask), shift(bmask)
    out = bytearray(width * height * 3); o = 0
    end = "little" if byte_order == 0 else "big"
    for y in range(height):
        row = px[y * bpl: y * bpl + width * step]
        for x in range(0, width * step, step):
            v = int.from_bytes(row[x:x + step], end)
            out[o] = (v & rmask) >> rs; out[o + 1] = (v & gmask) >> gs; out[o + 2] = (v & bmask) >> bs; o += 3
    return Image.frombytes("RGB", (width, height), bytes(out))


def _png(img) -> bytes:
    b = io.BytesIO(); img.save(b, "PNG"); return b.getvalue()


def _jpeg(img) -> bytes:
    b = io.BytesIO(); img.convert("RGB").save(b, "JPEG", quality=60); return b.getvalue()


def solid_mask_png(size=VIEWPORT, color=(255, 0, 255)) -> bytes:
    from PIL import Image
    return _png(Image.new("RGB", size, color))


def _limits(mem_mb, cpu_s):
    """preexec for every desktop process: own session (killable as a group), rlimits, no core dumps."""
    def pre():
        import resource
        os.setsid()
        for lim, v in ((resource.RLIMIT_AS, mem_mb * 1024 * 1024), (resource.RLIMIT_CPU, cpu_s), (resource.RLIMIT_CORE, 0),
                       (resource.RLIMIT_NOFILE, 512), (resource.RLIMIT_FSIZE, 256 * 1024 * 1024)):
            try: resource.setrlimit(lim, (v, v))
            except (ValueError, OSError): pass
    return pre


class LinuxDesktopDriver:
    """One virtual desktop for one member session. Same operation names as the browser driver where they make sense."""
    runtime = "desktop"

    def __init__(self, profile: Path, app="editor", viewport=VIEWPORT, which=shutil.which, popen=subprocess.Popen, run=subprocess.run,
                 mem_mb=None, cpu_s=3600, start_timeout=20):
        from .browser_session import DriverUnavailable, BrowserError
        self._BE = BrowserError
        p = probe(which)
        if p["state"] == "unsupported": raise DriverUnavailable("The desktop runtime can't start here: " + p["why"])
        argv = apps().get(app)
        if not argv or not which(argv[0]): raise BrowserError("bad_app", f"'{app}' is not an installed, allow-listed desktop app.", 400)
        if mem_mb is None:
            try:
                from . import sandbox as sb
                mem_mb = int(sb.settings()["agentpc_browser_mem_mb"])
            except Exception: mem_mb = 1024
        self.viewport, self.app, self._run, self._popen, self.capture = viewport, app, run, popen, p["capture"]
        self.closed = False; self.dead = False; self.procs: list = []; self.lock = threading.RLock()
        self.home = Path(tempfile.mkdtemp(prefix="mbdesk_")); os.chmod(self.home, 0o700)
        self.xauth = self.home / ".Xauthority"; self.xauth.touch(mode=0o600)
        pre = _limits(mem_mb, cpu_s)
        r_fd, w_fd = os.pipe()
        try:
            xvfb = popen(["Xvfb", "-displayfd", str(w_fd), "-screen", "0", f"{viewport[0]}x{viewport[1]}x24", "-nolisten", "tcp", "-auth", str(self.xauth),
                          "-noreset"], pass_fds=(w_fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=pre, env=self._env(None), close_fds=True)
            self.procs.append(xvfb); os.close(w_fd); w_fd = None
            num = self._read_display(r_fd, start_timeout)
            self.display = f":{num}"
            run(["xauth", "-f", str(self.xauth), "add", self.display, ".", secrets.token_hex(16)], check=True, capture_output=True, timeout=10, env=self._env(None))
            self.app_proc = popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=pre, env=self._env(self.display), cwd=str(self.home), close_fds=True)
            self.procs.append(self.app_proc)
            self.window = self._wait_window(start_timeout)
            self._x("windowsize", self.window, str(viewport[0]), str(viewport[1])); self._x("windowmove", self.window, "0", "0"); self._x("windowfocus", "--sync", self.window)
        except Exception as e:
            self.close()
            if isinstance(e, BrowserError): raise
            raise DriverUnavailable(f"The desktop runtime didn't start: {type(e).__name__}: {str(e)[:200]}")
        finally:
            for fd in (r_fd, w_fd):
                if fd is not None:
                    try: os.close(fd)
                    except OSError: pass
        self.channel = f"Xvfb{self.display} + {argv[0]}"
        self._sup = threading.Thread(target=self._supervise, name="member-desktop-supervisor", daemon=True); self._sup.start()

    def _env(self, display):
        e = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "LANG": "C.UTF-8", "XAUTHORITY": str(self.xauth), "NO_AT_BRIDGE": "1"}
        if display: e["DISPLAY"] = display
        return e

    @staticmethod
    def _read_display(fd, timeout):
        import select
        buf = b""; end = time.time() + timeout
        while time.time() < end and not buf.endswith(b"\n"):
            r, _, _ = select.select([fd], [], [], 0.2)
            if r:
                chunk = os.read(fd, 16)
                if not chunk: break
                buf += chunk
        if not buf.strip().isdigit(): raise RuntimeError("Xvfb did not report a display number")
        return int(buf.strip())

    def _x(self, *args, timeout=10, out=False):
        r = self._run(["xdotool", *[str(a) for a in args]], capture_output=True, timeout=timeout, env=self._env(self.display))
        if r.returncode != 0: raise self._BE("input_failed", "The desktop didn't accept that input.", 502)
        return (r.stdout or b"").decode("utf-8", "replace").strip() if out else None

    def _wait_window(self, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if self.app_proc.poll() is not None: raise RuntimeError("the desktop app exited at start")
            r = self._run(["xdotool", "search", "--onlyvisible", "--pid", str(self.app_proc.pid)], capture_output=True, timeout=5, env=self._env(self.display))
            ids = (r.stdout or b"").decode().split()
            if ids: return ids[0]
            time.sleep(0.2)
        raise RuntimeError("the desktop app opened no window")

    def _supervise(self):
        while not self.closed:
            if any(p.poll() is not None for p in self.procs): self.dead = True; break
            time.sleep(0.5)

    def alive(self): return not self.closed and not self.dead and all(p.poll() is None for p in self.procs)

    def close(self):
        if self.closed and not self.procs: return
        self.closed = True
        for p in reversed(self.procs):
            try: os.killpg(p.pid, signal.SIGTERM)
            except Exception:
                try: p.terminate()
                except Exception: pass
        for p in self.procs:
            try: p.wait(timeout=5)
            except Exception:
                try: os.killpg(p.pid, signal.SIGKILL)
                except Exception: pass
        self.procs = []
        shutil.rmtree(self.home, ignore_errors=True)

    # ---- observation
    def title(self):
        try: return self._x("getactivewindow", "getwindowname", out=True)[:200]
        except Exception: return ""
    def url(self): return ""
    def detect(self):
        return ["password"] if SENSITIVE_TITLE.search(self.title() or "") else []
    def observe(self):
        return {"url": "", "title": self.title(), "text": "", "fields": [], "runtime": "desktop", "app": self.app}
    def _frame(self):
        with self.lock:
            if self.capture and self.capture.startswith("xwd"):
                r = self._run(["xwd", "-root", "-silent", "-display", self.display], capture_output=True, timeout=10, env=self._env(self.display))
                if r.returncode != 0: raise self._BE("frame_failed", "The desktop frame couldn't be captured.", 502)
                return parse_xwd(r.stdout)
            from PIL import Image
            r = self._run(["ffmpeg", "-loglevel", "error", "-f", "x11grab", "-video_size", f"{self.viewport[0]}x{self.viewport[1]}", "-i", self.display,
                           "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, timeout=15, env=self._env(self.display))
            if r.returncode != 0: raise self._BE("frame_failed", "The desktop frame couldn't be captured.", 502)
            return Image.open(io.BytesIO(r.stdout)).convert("RGB")
    def masked_png(self):
        """Agent/watch view: a solid mask while a sign-in / password window is focused, else the real frame."""
        if self.detect(): return solid_mask_png(self.viewport)
        return _png(self._frame())
    def student_jpeg(self): return _jpeg(self._frame())
    def focused_sensitive(self): return bool(self.detect())

    # ---- agent actions (refused while a sensitive window is focused)
    def _agent_guard(self):
        if self.detect(): raise self._BE("sensitive_field", "A sign-in or password window is open: only the member types there.", 403)
    def agent_type(self, text): self._agent_guard(); self._x("type", "--delay", "12", "--", str(text)[:500])
    def agent_key(self, key):
        k = _KEYMAP.get(key, key)
        if not KEYS_OK.match(k): raise self._BE("bad_plan", "That key isn't supported.", 400)
        self._agent_guard(); self._x("key", k)
    def agent_click_at(self, x, y):
        self._agent_guard(); self._x("mousemove", "--sync", int(x), int(y), "click", "1")
    def goto(self, url): raise self._BE("unsupported", "A desktop session has no address bar; open a browser session for web pages.", 400)
    # ---- student input (only with the lease)
    def s_click(self, x, y): self._x("mousemove", "--sync", int(x), int(y), "click", "1")
    def s_type(self, text): self._x("type", "--delay", "8", "--", text)
    def s_key(self, key):
        k = _KEYMAP.get(key, key)
        if not KEYS_OK.match(k): raise self._BE("bad_input", "That key isn't supported.", 400)
        self._x("key", k)
    def s_scroll(self, dx, dy):
        if dy: self._x("click", "--repeat", min(10, max(1, abs(int(dy)) // 100)), "5" if dy > 0 else "4")
    def s_back(self): self._x("key", "alt+Left")
