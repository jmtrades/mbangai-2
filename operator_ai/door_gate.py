"""Phase 4: non-members see only the landing page, also when the app is served directly (Render runs app:app with no public proxy).

The same rule as public_proxy's ux1 lockdown, applied inside the app:
  - "/" and /preview/ (and any SPA fallback) serve web/dist/door.html (landing, sign-in, sign-up, join, reset, waitlist) to a visitor
    without a live session, and the signed-in app (index.html) only to a signed-in one;
  - /preview/assets/* is limited to the files in web/dist/door-assets.json (written at build time) for anonymous visitors, so the app
    bundle itself isn't handed out; media to the landing artwork; icons, manifest, theme script and service worker stay public.
Kept free of httpx so importing it never opens a client (public_proxy does).
"""
import json, re
from pathlib import Path

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
DOOR_MEDIA = re.compile(r"^media/(hero-light|coach-mark)\.(avif|webp)$")
DOOR_STATIC = re.compile(r"^(icon\.svg|icon-maskable\.svg|brand-mark\.(?:png|svg)|manifest\.webmanifest|theme-init\.js|door-route\.js|sw\.js|favicon\.ico)$")
_door = {"mt": None, "set": frozenset()}


def door_assets(dist=None):
    """Asset file names the public door may load (mtime-cached; empty if the build predates the door)."""
    f = Path(dist or WEB_DIST) / "door-assets.json"
    try: mt = f.stat().st_mtime
    except OSError: return frozenset()
    if _door["mt"] != mt:
        try: _door["set"] = frozenset(json.loads(f.read_text(encoding="utf-8")).get("assets") or ())
        except Exception: _door["set"] = frozenset()
        _door["mt"] = mt
    return _door["set"]


def built(dist=None):
    d = Path(dist or WEB_DIST)
    return bool(door_assets(d)) and (d / "door.html").is_file()


def anon_may_load(path):
    """True if a visitor without a session may load /preview/<path> as a file (not the app page itself)."""
    if DOOR_STATIC.match(path) or DOOR_MEDIA.match(path): return True
    if path.startswith("assets/"): return path[len("assets/"):] in door_assets()
    return False
