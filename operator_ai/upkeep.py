"""P9 addendum O3: in-app upkeep for a host with no cron (Render). Leader process only (app._background), never paid, never sends.

  * daily application-state backup: scripts/state_backup.py backup -> BACKUP_DIR (Render: /data/backups, the persistent disk).
    Skipped (and logged) when free disk is under 3x the last archive; the newest KEEP archives are kept, older data_*.tgz removed.
  * weekly restore drill on the newest archive: scripts/restore_drill.py --no-boot (archive-only: unpack, PRAGMA integrity_check,
    MANIFEST checksums; no second app process on a small host). Its report says mode "archive".
  * daily knowledge-store verify (shallow: ledger chain, blobs present, index, read view) -> KNOWLEDGE_STORE/integrity.json, so the
    owner's System health reads today's result instead of the one baked into the seed.

OPERATOR_UPKEEP=0 turns the loop off (a box with its own cron: deploy/systemd). Every step is a subprocess with a timeout, so a stuck
step never blocks the app. State: DATA_DIR/run/upkeep.json (last run per step, ok, short message; no file contents)."""
import glob, json, os, shutil, subprocess, sys, threading, time
from pathlib import Path
from . import config

ROOT = Path(__file__).resolve().parent.parent
KEEP = int(os.environ.get("OPERATOR_UPKEEP_KEEP", "7"))
EVERY = {"backup": 24 * 3600, "drill": 7 * 24 * 3600, "ks_verify": 24 * 3600}
TICK_S = 3600
FIRST_DELAY_S = float(os.environ.get("OPERATOR_UPKEEP_FIRST_S", "600"))   # let the app warm up after a deploy first

def on(): return os.environ.get("OPERATOR_UPKEEP", "1").strip().lower() not in ("0", "off", "false", "no")
def backup_dir() -> Path: return Path(getattr(config, "BACKUP_DIR", None) or (Path(config.DATA_DIR) / "backups"))
def _state_file() -> Path:
    d = Path(config.DATA_DIR) / "run"; d.mkdir(parents=True, exist_ok=True); return d / "upkeep.json"
def state():
    try: return json.loads(_state_file().read_text())
    except Exception: return {}
def _save(step, ok, msg):
    s = state(); s[step] = {"at": time.time(), "ok": bool(ok), "msg": str(msg)[-300:]}
    try: _state_file().write_text(json.dumps(s, indent=1))
    except OSError: pass
    return s[step]

def archives():
    return sorted(glob.glob(str(backup_dir() / "data_*.tgz")), key=os.path.getmtime)

def _run(args, timeout, env=None):
    p = subprocess.run([sys.executable, *args], cwd=str(ROOT), env={**os.environ, **(env or {})}, capture_output=True, text=True, timeout=timeout)
    out = (p.stdout or "").strip().splitlines(); err = (p.stderr or "").strip().splitlines()
    return p.returncode == 0, (out[-1] if out else "") or (err[-1] if err else f"exit {p.returncode}")

def prune(keep=KEEP):
    fs = archives(); gone = fs[:-keep] if keep > 0 else []
    for f in gone:
        try: os.remove(f)
        except OSError: pass
    return len(gone)

def backup():
    bk = backup_dir(); bk.mkdir(parents=True, exist_ok=True)
    last = archives()
    if last:
        need = 3 * os.path.getsize(last[-1]); free = shutil.disk_usage(bk).free
        if free < need: return _save("backup", False, f"skipped: {free // 2**20} MB free, need {need // 2**20} MB (3x the last archive)")
    ok, msg = _run(["scripts/state_backup.py", "backup", "--data", str(config.DATA_DIR), "--out", str(bk)], timeout=1800)
    if ok: prune()
    return _save("backup", ok, msg)

def drill():
    if not archives(): return _save("drill", False, "no backup archive yet")
    ok, msg = _run(["scripts/restore_drill.py", "--no-boot"], timeout=1800, env={"OPERATOR_BACKUP_DIR": str(backup_dir())})
    return _save("drill", ok, msg)

def ks_verify():
    ok, msg = _run(["-c", "import json,sys; from operator_ai import knowledge_store as K; r=K.verify(deep=False, write=True); "
                    "print('ok' if r['ok'] else 'FAILED: ' + '; '.join(r['problems'])[:200]); sys.exit(0 if r['ok'] else 1)"], timeout=1800)
    return _save("ks_verify", ok, msg)

STEPS = {"backup": backup, "drill": drill, "ks_verify": ks_verify}

def due(now=None):
    now = now or time.time(); s = state(); out = []
    for k in ("backup", "drill", "ks_verify"):
        last = (s.get(k) or {}).get("at") or 0
        if k == "drill" and not archives(): continue
        if now - last >= EVERY[k]: out.append(k)
    return out

def tick(now=None):
    """Run every step that is due, backup before drill. Returns {step: result}."""
    res = {}
    for k in due(now):
        try: res[k] = STEPS[k]()
        except Exception as e: res[k] = _save(k, False, f"{type(e).__name__}: {e}")
    return res

def start():
    if not on(): return False
    def loop():
        time.sleep(FIRST_DELAY_S)
        while True:
            try: tick()
            except Exception as e: print("upkeep:", type(e).__name__, e)
            time.sleep(TICK_S)
    threading.Thread(target=loop, daemon=True, name="upkeep").start(); return True
