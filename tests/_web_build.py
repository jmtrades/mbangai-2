"""Builds the web bundle (web/dist) for tests that need the built interface, so they do not depend on the machine they run on.

`ensure_built()` does nothing when web/dist is complete (and, with `rebuild_stale=True`, newer than its sources). Otherwise it runs
`npm ci` (only when web/node_modules has no vite) and `npm run build` in web/. A lock directory inside web/ keeps two test processes
in the same checkout from building at once: the second one waits and then finds the bundle built.

node / npm are looked up on PATH first and then in the usual install folders, because the suite runs with a minimal PATH.
`npm ci` is the only step that talks to the package registry; a dead test proxy (127.0.0.1:9) is dropped for that one command.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DIST = WEB / "dist"
OUTPUTS = ("index.html", "door.html", "door-assets.json")
LOCK = WEB / ".web-build.lock.tsbuildinfo"      # a name web/.gitignore already ignores (*.tsbuildinfo); removed when the build ends
LOCK_STALE_S = 330      # longer than the suite's 300 s per-file cap: a holder older than this was killed half way
_NODE_DIRS = (r"C:\Program Files\nodejs", r"C:\Program Files (x86)\nodejs", "/usr/local/bin", "/usr/bin", "/opt/homebrew/bin")


def _sources():
    yield from (WEB / n for n in ("index.html", "door.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json"))
    yield ROOT / "operator_ai" / "brand_rule.json"
    for d in ("src", "public", "scripts"):
        yield from (p for p in (WEB / d).rglob("*") if p.is_file())


def built(dist: Path = DIST) -> bool:
    return all((dist / n).is_file() for n in OUTPUTS)


def stale(dist: Path = DIST) -> bool:
    """True when any source file is newer than the oldest of the bundle's entry files."""
    if not built(dist): return True
    done = min((dist / n).stat().st_mtime for n in OUTPUTS)
    return any(p.is_file() and p.stat().st_mtime > done for p in _sources())


def _npm():
    """(npm executable, folder holding node) or (None, None)."""
    names = ("npm.cmd", "npm") if os.name == "nt" else ("npm",)
    for n in names:
        w = shutil.which(n)
        if w: return w, str(Path(w).parent)
    for d in [os.environ.get(k) and os.path.join(os.environ[k], "nodejs") for k in ("ProgramFiles", "ProgramW6432")] + list(_NODE_DIRS):
        for n in names:
            if d and (Path(d) / n).is_file(): return str(Path(d) / n), d
    return None, None


def _run(cmd, env, timeout):
    r = subprocess.run(cmd, cwd=WEB, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    assert r.returncode == 0, f"`{' '.join(cmd[1:])}` failed in web/ (exit {r.returncode}):\n{(r.stdout or '')[-3000:]}\n{(r.stderr or '')[-3000:]}"


def _build():
    npm, node_dir = _npm()
    assert npm, "web/dist is not built and npm was not found (install Node.js, then `cd web && npm ci && npm run build`)"
    env = dict(os.environ)
    env["PATH"] = node_dir + os.pathsep + env.get("PATH", "")
    if not any((WEB / "node_modules" / ".bin" / n).exists() for n in ("vite", "vite.cmd")):
        ci_env = {k: v for k, v in env.items() if not (k.upper() in ("HTTP_PROXY", "HTTPS_PROXY") and "127.0.0.1:9" in v)}
        _run([npm, "ci", "--prefer-offline", "--no-audit", "--no-fund"], ci_env, 600)
    _run([npm, "run", "build"], env, 600)
    assert built(), "the web build finished without web/dist/index.html, door.html and door-assets.json"


def ensure_built(rebuild_stale: bool = False) -> Path:
    """web/dist, built here first when it is missing (or, with rebuild_stale, older than its sources)."""
    need = (lambda: stale()) if rebuild_stale else (lambda: not built())
    if not need(): return DIST
    while True:
        try:
            LOCK.mkdir(); break
        except FileExistsError:
            try: age = time.time() - LOCK.stat().st_mtime
            except FileNotFoundError: continue
            if age > LOCK_STALE_S:      # a build that was killed half way
                try: LOCK.rmdir()
                except OSError: pass
                continue
            time.sleep(2)
    try:
        if need(): _build()      # the process that held the lock before us may have just built it
    finally:
        try: LOCK.rmdir()
        except OSError: pass
    return DIST
