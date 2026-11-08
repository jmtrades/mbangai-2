"""agentichard: hard guard on LIVE ad-safety state.

Incident (honesty1, 3 Nov): a 'hardening3-smoke' run wrote ad_safety.json against the LIVE data dir and unfroze the kill switch.

Rule enforced here, fail closed:
  * The protected live state is: ad_safety.json (+ its lock and audit log), the spend_guard tables in a live database
    (spend_requests, ad_spend_audit), and Meta config (settings meta_*/live_meta_*, vault connections meta_ads/social_meta).
  * A write to that state is allowed only from the live server process (uvicorn operator_ai.app:app whose own data dir is
    live) or from the owner CLI (scripts/ad_safety_cli.py, via="owner_cli"). ad_safety.json additionally needs via in
    {"owner_ui","owner_cli"}: the owner kill-switch route or the CLI, both of which write an audit entry.
  * Any test / smoke / eval process (PYTEST_CURRENT_TEST, OPERATOR_TEST, pytest/evals loaded, a smoke/test/eval script), and
    any process whose own data dir is not live, is refused, even if it points at live files. Writes to non-live (staging/test)
    data are never affected.
"""
from __future__ import annotations
import os, sys
from pathlib import Path

PROTECTED_SETTING_PREFIXES = ("meta_", "live_meta_", "ad_safety", "spend_guard")
PROTECTED_CONNECTIONS = ("meta_ads", "social_meta")
OWNER_VIAS = ("owner_ui", "owner_cli")
_TESTY = ("smoke", "test", "eval", "bench", "stress", "probe", "fuzz", "scenario")

class LiveWriteRefused(PermissionError):
    pass

def _truthy(v): return str(v or "").strip().lower() not in ("", "0", "false", "no", "off")

BOX_ROOT = "/workspace/operator-ai"   # the datacenter box checkout; its data/ is the live state this guard was written for

def _box_live_exists() -> bool: return os.path.isdir(BOX_ROOT + "/data")

def live_roots() -> list[Path]:
    env_root = os.environ.get("OPERATOR_LIVE_ROOT")
    roots = [(env_root or BOX_ROOT) + "/data"]
    if not env_root and not _box_live_exists():
        # Another host (Windows, docker, a laptop): the server runs with OPERATOR_DATA_DIR unset, i.e. on the checkout's default
        # data dir (config.DATA_DIR before any override). Treat that as live too, so the guard is never inert here. Deliberately
        # NOT config.DATA_DIR itself: a test/staging process pointed at its own dir must keep writing there freely.
        from . import config
        roots.append(str(config.ROOT / "data"))
    roots += [x for x in os.environ.get("OPERATOR_LIVE_DATA_DIRS", "").split(os.pathsep) if x.strip()]
    out = []
    for r in roots:
        try: out.append(Path(r).resolve())
        except OSError: pass
    return out

def is_live_path(p) -> bool:
    try: rp = Path(p).resolve()
    except OSError: return True   # can't tell: treat as live (fail closed)
    return any(rp == r or rp.is_relative_to(r) for r in live_roots())

def test_reasons() -> list[str]:
    """Why this process counts as a test/smoke/eval process (empty = not detected)."""
    r = []
    if os.environ.get("PYTEST_CURRENT_TEST"): r.append("PYTEST_CURRENT_TEST")
    if _truthy(os.environ.get("OPERATOR_TEST")): r.append("OPERATOR_TEST")
    if _truthy(os.environ.get("OPERATOR_EVAL")): r.append("OPERATOR_EVAL")
    for m in ("pytest", "_pytest", "evals", "agentic_evals"):
        if m in sys.modules: r.append(f"module {m}"); break
    argv = " ".join(os.path.basename(a) for a in (sys.argv or [])[:3]).lower()
    if any(t in argv for t in _TESTY): r.append("test-like command line")
    return r

def _own_data_dir():
    from . import config
    return Path(config.DATA_DIR)

def is_live_server() -> bool:
    argv = " ".join(sys.argv or [])
    return "uvicorn" in argv and "operator_ai.app:app" in argv and is_live_path(_own_data_dir())

def refuse_reason(path, what: str, via: str | None = None, need_owner_via: bool = False) -> str | None:
    """None when the write may go ahead; otherwise a short reason. Only writes to LIVE files are ever refused."""
    if not is_live_path(path): return None
    t = test_reasons()
    if t: return f"{what}: test/smoke/eval process may not write live state ({', '.join(t)})"
    if not is_live_path(_own_data_dir()): return f"{what}: this process runs on a non-live data dir and may not write live state"
    if via == "owner_cli" and os.path.basename((sys.argv or [""])[0]) == "ad_safety_cli.py": return None
    if not is_live_server(): return f"{what}: live writes only come from the live server or the owner CLI"
    if need_owner_via and via not in OWNER_VIAS: return f"{what}: only the owner kill-switch screen or CLI may change this"
    return None

def check(path, what: str, via: str | None = None, need_owner_via: bool = False):
    why = refuse_reason(path, what, via, need_owner_via)
    if why:
        try: sys.stderr.write(f"[live_guard] REFUSED {why} -> {path}\n")
        except Exception: pass
        raise LiveWriteRefused(why)

def check_db(what: str):
    from . import db
    check(db.path(), what)

def protected_setting(k) -> bool: return str(k or "").startswith(PROTECTED_SETTING_PREFIXES)
