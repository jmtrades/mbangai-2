"""P9 addendum O3: in-app upkeep for a host with no cron (Render). Leader process only (app._background), never paid, never sends.

  * daily application-state backup: scripts/state_backup.py backup -> BACKUP_DIR (Render: /data/backups, the persistent disk).
    Skipped (and logged) when free disk is under 3x the last archive; the newest KEEP archives are kept, older data_*.tgz removed.
  * weekly restore drill on the newest archive: scripts/restore_drill.py --no-boot (archive-only: unpack, PRAGMA integrity_check,
    MANIFEST checksums; no second app process on a small host). Its report says mode "archive".
  * daily knowledge-store verify (shallow: ledger chain, blobs present, index, read view) -> KNOWLEDGE_STORE/integrity.json, so the
    owner's System health reads today's result instead of the one baked into the seed.
  * B17: weekly knowledge-store restore drill (`knowledge_store restore-drill --auto`: the mirror packs if reachable, else the image
    seed) into an isolated temp dir, no effect replay -> KNOWLEDGE_STORE/restore_drill.json. Before B17 nothing on Render ran it, so
    the seed's report just aged ("9.6 days old").
  * B17: a failed step is retried after RETRY_S (6 h), not a whole period later; and when either drill report is older than
    STALE_DRILL_S (8 days) or missing, the owner gets an in-app notification (at most one a day). Nothing leaves the app.

OPERATOR_UPKEEP=0 turns the loop off (a box with its own cron: deploy/systemd). Every step is a subprocess with a timeout, so a stuck
step never blocks the app. State: DATA_DIR/run/upkeep.json (last run per step, ok, short message; no file contents)."""
import glob, json, os, shutil, subprocess, sys, threading, time
from pathlib import Path
from . import config

ROOT = Path(__file__).resolve().parent.parent
KEEP = int(os.environ.get("OPERATOR_UPKEEP_KEEP", "7"))
EVERY = {"backup": 24 * 3600, "drill": 7 * 24 * 3600, "ks_verify": 24 * 3600, "ks_drill": 7 * 24 * 3600}
RETRY_S = 6 * 3600                 # B17: a failed step tries again after 6 h
STALE_DRILL_S = 8 * 24 * 3600      # B17: owner alert when a drill report is older than this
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

def _ks_root(): return Path(getattr(config, "KNOWLEDGE_STORE", "") or "")
def _ks_present():
    r = _ks_root(); return bool(str(r)) and (r / "ledger" / "ledger.jsonl").exists()

def ks_drill():
    """B17: weekly knowledge-store restore drill into an isolated temp dir (no effect replay); the report lands in restore_drill.json."""
    ok, msg = _run(["-m", "operator_ai.knowledge_store", "restore-drill", "--auto"], timeout=3600)
    try:
        r = json.loads((_ks_root() / "restore_drill.json").read_text())
        msg = ("ok" if r.get("ok") else "FAILED: " + "; ".join(r.get("problems") or [])[:200]) + f" (source: {r.get('source')}, {r.get('seconds')} s)"
    except Exception: pass
    return _save("ks_drill", ok, msg)

def offsite():
    """G5: encrypted copy of the newest archive to the S3-compatible bucket (offsite_backup.py). Only when configured."""
    from . import offsite_backup as _ob
    prev_ok = (state().get("offsite") or {}).get("ok_at")
    ok, msg = _ob.upload()
    r = _save("offsite", ok, msg)
    ok_at = r["at"] if ok else prev_ok   # a failed try keeps the time of the last good copy (the age alert reads it)
    if ok_at:
        s = state(); s["offsite"]["ok_at"] = ok_at; r["ok_at"] = ok_at
        try: _state_file().write_text(json.dumps(s, indent=1))
        except OSError: pass
    return r

def offsite_drill():
    """G5: weekly restore drill FROM the off-site copy into an isolated temp dir; reports RTO (s) and RPO (h)."""
    from . import offsite_backup as _ob
    rep = _ob.drill()
    msg = ("ok" if rep.get("ok") else "FAILED: " + "; ".join(rep.get("problems") or [])[:200]) + \
          f" (copy {rep.get('object')}, rto {rep.get('rto_s')} s, rpo {rep.get('rpo_h')} h)"
    return _save("offsite_drill", rep.get("ok"), msg)

STEPS = {"backup": backup, "drill": drill, "ks_verify": ks_verify, "ks_drill": ks_drill, "offsite": offsite, "offsite_drill": offsite_drill}
EVERY.update({"offsite": 24 * 3600, "offsite_drill": 7 * 24 * 3600})

def _offsite_on():
    try:
        from . import offsite_backup as _ob; return _ob.configured()
    except Exception: return False

def due(now=None):
    now = now or time.time(); s = state(); out = []
    for k in ("backup", "drill", "ks_verify", "ks_drill", "offsite", "offsite_drill"):
        st = s.get(k) or {}; last = st.get("at") or 0
        if k == "drill" and not archives(): continue
        if k == "ks_drill" and not _ks_present(): continue
        if k in ("offsite", "offsite_drill") and (not _offsite_on() or not archives()): continue
        if k == "offsite" and (s.get("backup") or {}).get("ok") and (s.get("backup") or {}).get("at", 0) > last: out.append(k); continue   # a new archive: copy it now
        if now - last >= EVERY[k] or (st and not st.get("ok") and now - last >= RETRY_S): out.append(k)
    return out

def drill_ages(now=None):
    """Age in seconds of the newest app-state drill report (backups/restore_drill_*.json) and of the knowledge-store drill report.
    None = no report. Read-only."""
    now = now or time.time(); out = {}
    fs = glob.glob(str(backup_dir() / "restore_drill_*.json"))
    out["app_state"] = (now - max(os.path.getmtime(f) for f in fs)) if fs else None
    p = _ks_root() / "restore_drill.json"
    out["knowledge_store"] = (now - p.stat().st_mtime) if _ks_present() and p.exists() else (None if _ks_present() else "n/a")
    return out

def stale_alert(now=None, notify=True):
    """B17: owner notification when a drill is more than 8 days old (or has never run). In-app only, at most once per 24 h."""
    now = now or time.time(); ages = drill_ages(now); stale = []
    for k, label in (("app_state", "Backup restore drill"), ("knowledge_store", "Knowledge store restore drill")):
        a = ages.get(k)
        if a == "n/a": continue
        if k == "app_state" and a is None and not archives(): continue   # no backup yet: the backup alert covers it
        if a is None: stale.append(f"{label} has never run")
        elif a > STALE_DRILL_S: stale.append(f"{label} is {round(a / 86400, 1)} days old")
    if not stale or not notify: return stale
    s = state(); last = (s.get("stale_alert") or {}).get("at") or 0
    if now - last < 24 * 3600: return stale
    try:
        from . import db, notifications
        with db.use(db.DB):
            for o in db.q("SELECT username FROM users WHERE role='owner' AND demo=0") or []:
                notifications.add(o["username"], "Restore drill overdue", "#/owner", kind="warn",
                                  body="; ".join(stale) + ". The weekly drill runs inside the app; System health shows the last result and why it failed.")
    except Exception as e: print("upkeep stale alert:", type(e).__name__)
    _save("stale_alert", True, "; ".join(stale))
    return stale

def tick(now=None):
    """Run every step that is due, backup before drill. Returns {step: result}."""
    res = {}
    for k in due(now):
        try: res[k] = STEPS[k]()
        except Exception as e: res[k] = _save(k, False, f"{type(e).__name__}: {e}")
    try: stale_alert(now)
    except Exception as e: print("upkeep stale alert:", type(e).__name__, e)
    return res

def start():
    if not on(): return False
    from . import shutdown
    def loop():
        if shutdown.wait(FIRST_DELAY_S): return   # the app is shutting down: no backup / drill / verify starts now
        while True:
            try: tick()
            except Exception as e: print("upkeep:", type(e).__name__, e)
            if shutdown.wait(TICK_S): return
    threading.Thread(target=loop, daemon=True, name="upkeep").start(); return True
