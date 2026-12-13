"""Where the headless-Chrome binary lives. OPERATOR_CHROME overrides everything. On Linux the first that exists of: Google Chrome
(/usr/bin/google-chrome, the path the deployment always used), Debian/Ubuntu Chromium, and the Chromium Playwright installed into
PLAYWRIGHT_BROWSERS_PATH (deploy/Dockerfile puts it in /opt/ms-playwright). Windows (local development) uses the standard Chrome /
Edge install locations. When nothing is found, path() still returns /usr/bin/google-chrome and available() is False, so callers
can say "no Chrome on this host" and take a path that doesn't need it."""
import glob, os, shutil

LINUX = "/usr/bin/google-chrome"
_LINUX_FIXED = (LINUX, "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium")

def _playwright_chromes():
    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "", "/opt/ms-playwright", os.path.expanduser("~/.cache/ms-playwright")]
    out = []
    for r in roots:
        if not r or r == "0" or not os.path.isdir(r): continue
        for pat in ("chromium-*/chrome-linux*/chrome", "chromium_headless_shell-*/chrome-linux*/headless_shell",
                    "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell"):
            out += sorted(glob.glob(os.path.join(r, pat)), reverse=True)   # newest revision first
    return out

def _linux(): return os.name != "nt"

def candidates():
    if os.environ.get("OPERATOR_CHROME"): return [os.environ["OPERATOR_CHROME"]]
    if _linux():
        return list(_LINUX_FIXED) + [shutil.which("chromium") or "", shutil.which("google-chrome") or ""] + _playwright_chromes()
    cands = [shutil.which("chrome"), shutil.which("msedge")]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"), os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    return [c for c in cands if c]

def path():
    if os.environ.get("OPERATOR_CHROME"): return os.environ["OPERATOR_CHROME"]
    return next((c for c in candidates() if c and os.path.isfile(c)), LINUX)

def available():
    p = path()
    return bool(p) and os.path.isfile(p)


# Headless Chrome otherwise dials Google on startup (component update, sync, metrics, domain reliability, safe browsing).
# The offline suite's socket guard records that dial and fails whichever test launched the browser.
QUIET_FLAGS = (
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-domain-reliability",
    "--disable-sync",
    "--metrics-recording-only",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-client-side-phishing-detection",
    "--no-pings",
    "--disable-quic",
    "--mute-audio",
    "--disable-extensions",
)


def quiet_args(offline_proxy=False):
    """Flags for a headless launch. offline_proxy sends non-loopback traffic at a closed local port so a startup
    probe cannot leave the machine. Loopback stays on Chrome's default proxy bypass, so a local app still loads."""
    args = ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", *QUIET_FLAGS]
    if offline_proxy:
        args.append("--proxy-server=http://127.0.0.1:9")
    return args
