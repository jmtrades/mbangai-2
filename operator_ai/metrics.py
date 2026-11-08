"""ent-v1 request metrics + owner system health (in-app only: nothing is ever sent anywhere).
Each app worker keeps a 5-minute window of (time, ms, 5xx) and writes a small snapshot to DATA_DIR/run/metrics-<pid>.json at
most every 10s; the owner command centre aggregates every fresh snapshot, so error rate / p95 cover all worker processes."""
import json, os, threading, time
from collections import deque
from pathlib import Path
from . import config

WINDOW_S = 300
_q, _lk, _last = deque(maxlen=20000), threading.Lock(), {"w": 0.0}

def _dir():
    d = Path(config.DATA_DIR) / "run"; d.mkdir(parents=True, exist_ok=True); return d

def record(status, ms, now=None):
    now = now or time.time()
    with _lk:
        _q.append((now, ms, status >= 500))
        if now - _last["w"] < 10: return
        _last["w"] = now
    try: flush(now)
    except Exception: pass

def _window(now):
    with _lk: rows = [r for r in _q if r[0] >= now - WINDOW_S]
    return rows

def flush(now=None):
    now = now or time.time(); rows = _window(now)
    p = _dir() / f"metrics-{os.getpid()}.json"; tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"pid": os.getpid(), "at": now, "ms": [r[1] for r in rows][-5000:], "n": len(rows), "err": sum(r[2] for r in rows)}))
    os.replace(tmp, p)

def aggregate(now=None):
    now = now or time.time()
    try: flush(now)
    except Exception: pass
    ms, n, err, workers = [], 0, 0, 0
    for f in _dir().glob("metrics-*.json"):
        try: j = json.loads(f.read_text())
        except Exception: continue
        if now - j.get("at", 0) > 120:   # a worker that stopped reporting: drop its stale snapshot
            try: f.unlink()
            except OSError: pass
            continue
        workers += 1; ms += j.get("ms", []); n += j.get("n", 0); err += j.get("err", 0)
    ms.sort()
    p95 = ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else None
    # unknown is never shown as 0: with no requests in the window there is no error rate (None + data_status "no_data")
    return {"workers_reporting": workers, "requests_5m": n, "errors_5m": err, "error_rate_pct": round(100 * err / n, 2) if n else None, "p95_ms": p95,
            "data_status": "ok" if n else "no_data", "as_of": now}

def _backup_age_h():
    best = None
    for d in (Path(config.DATA_DIR) / "backups", Path(getattr(config, "BACKUP_DIR", "")) if getattr(config, "BACKUP_DIR", None) else None):
        if not d or not d.is_dir(): continue
        for f in d.iterdir():
            try: m = f.stat().st_mtime
            except OSError: continue
            best = m if best is None or m > best else best
    return None if best is None else round((time.time() - best) / 3600, 1)

def _knowledge():
    p = Path(config.DATA_DIR) / "knowledge_dataset" / "integrity.json"
    try:
        import json; d = json.loads(p.read_text()); d["age_h"] = round((time.time() - p.stat().st_mtime) / 3600, 1); return d
    except Exception: return None

def _knowledge_store():
    """datacenter-v1: the knowledge store's integrity.json (daily verify) and restore_drill.json (weekly drill from the mirror alone)."""
    import json
    root = Path(config.KNOWLEDGE_STORE); out = {}
    for k, f in (("integrity", "integrity.json"), ("drill", "restore_drill.json")):
        p = root / f
        try: d = json.loads(p.read_text()); d["age_h"] = round((time.time() - p.stat().st_mtime) / 3600, 1); out[k] = d
        except Exception: out[k] = None
    return out if (root / "ledger").exists() else None

def _restore_drill():
    """build1: newest restore_drill_*.json (weekly cron). None if no drill has ever run."""
    import json, glob
    fs = set()
    for d in {str(getattr(config, "BACKUP_DIR", "")), str(Path(config.ROOT) / "backups")}:
        if d: fs.update(glob.glob(os.path.join(d, "restore_drill_*.json")))
    if not fs: return None
    f = max(fs, key=os.path.getmtime)
    try: d = json.loads(Path(f).read_text())
    except Exception: d = {"ok": False, "checks": [{"check": "report unreadable", "ok": False}]}
    return {"ok": bool(d.get("ok")), "age_d": round((time.time() - os.path.getmtime(f)) / 86400, 1), "report": os.path.basename(f),
            "failed": [c.get("check") for c in d.get("checks", []) if not c.get("ok")][:5]}

# thresholds (env-tunable). Alerts are shown in the owner command centre only.
LIMITS = {"error_rate_pct": float(os.environ.get("OPERATOR_ALERT_ERR_PCT", "2")), "p95_ms": int(os.environ.get("OPERATOR_ALERT_P95_MS", "5000")),
          "queue_depth": int(os.environ.get("OPERATOR_ALERT_QUEUE", "200")), "disk_free_mb": int(os.environ.get("OPERATOR_ALERT_DISK_MB", "2000")),
          "mem_avail_mb": int(os.environ.get("OPERATOR_ALERT_MEM_MB", "1500")), "backup_age_h": float(os.environ.get("OPERATOR_ALERT_BACKUP_H", "26"))}

def system(sysm):
    """sysm: app._sys_metrics() of this process. Returns tiles + alerts for the owner command centre."""
    a = aggregate(); age = _backup_age_h()
    tiles = {**a, "queue_depth": sysm.get("queue_depth"), "job_workers": sysm.get("job_workers"), "disk_free_mb": sysm.get("disk_free_mb"),
             "disk_used_pct": sysm.get("disk_used_pct"), "mem_avail_mb": sysm.get("mem_avail_mb"), "backup_age_h": age, "role": sysm.get("role")}
    alerts = []
    def al(level, key, text): alerts.append({"level": level, "key": key, "text": text})
    if a["requests_5m"] >= 20 and (a["error_rate_pct"] or 0) > LIMITS["error_rate_pct"]: al("red", "errors", f"{a['error_rate_pct']}% of requests failed in the last 5 minutes. See Errors for the refs.")
    if a["p95_ms"] and a["requests_5m"] >= 20 and a["p95_ms"] > LIMITS["p95_ms"]: al("amber", "latency", f"Slow: 95% of requests took up to {a['p95_ms']} ms in the last 5 minutes.")
    q = sysm.get("queue_depth")
    if q is not None and q > LIMITS["queue_depth"]: al("amber", "queue", f"{q} background jobs waiting.")
    c = sysm.get("cluster")
    if c:   # audit fix: judged from the leader lock + heartbeat, whichever worker answered
        if not c.get("leader_held"): al("red", "workers", "No leader process: background jobs, schedules and goal runs are not running.")
        elif c.get("hb_age_s") is None or c["hb_age_s"] > 60: al("red", "workers", f"The leader's heartbeat is {'missing' if c.get('hb_age_s') is None else str(int(c['hb_age_s'])) + 's old'}: background job workers may be stuck.")
        elif not c.get("leader_job_workers"): al("red", "workers", "Background job workers are not running.")
    elif sysm.get("role") == "leader" and not sysm.get("job_workers"): al("red", "workers", "Background job workers are not running.")
    if sysm.get("disk_free_mb") is not None and sysm["disk_free_mb"] < LIMITS["disk_free_mb"]: al("red", "disk", f"Disk almost full: {sysm['disk_free_mb']} MB free.")
    if sysm.get("mem_avail_mb") is not None and sysm["mem_avail_mb"] < LIMITS["mem_avail_mb"]: al("amber", "memory", f"Memory low: {sysm['mem_avail_mb']} MB available.")
    if age is None: al("amber", "backup", "No backup found yet.")
    elif age > LIMITS["backup_age_h"]: al("amber", "backup", f"Last backup is {age} hours old.")
    kd = _knowledge()
    if kd is not None:   # build1: the permanent knowledge dataset's daily integrity check
        if not kd.get("ok"): al("red", "knowledge", "Knowledge dataset integrity check FAILED: " + ("; ".join(p for l in kd.get("locations", []) for p in l.get("problems", []))[:200] or "see data/knowledge_dataset/integrity.json"))
        elif kd.get("age_h", 0) > 50: al("amber", "knowledge", f"Knowledge dataset not checked for {kd['age_h']} hours (daily cron).")
    tiles["knowledge_version"] = (kd or {}).get("current")
    ks = _knowledge_store()
    if ks is not None:   # datacenter-v1: the permanent knowledge store (the app's only knowledge source)
        i, d = ks["integrity"], ks["drill"]
        if i is None: al("amber", "knowledge_store", "Knowledge store has not been verified yet (daily cron: python -m operator_ai.knowledge_store daily).")
        elif not i.get("ok"): al("red", "knowledge_store", "Knowledge store integrity check FAILED: " + ("; ".join(i.get("problems", []))[:220] or "see data/knowledge_store/integrity.json"))
        elif i.get("age_h", 0) > 50: al("amber", "knowledge_store", f"Knowledge store not verified for {i['age_h']} hours (daily cron).")
        if d is None: al("amber", "knowledge_store_drill", "No knowledge store restore drill yet (weekly cron).")
        elif not d.get("ok"): al("red", "knowledge_store_drill", "Knowledge store restore drill FAILED: " + "; ".join(d.get("problems", []))[:200])
        elif d.get("age_h", 0) > 8 * 24: al("amber", "knowledge_store_drill", f"Knowledge store restore drill is {round(d['age_h'] / 24, 1)} days old (weekly cron).")
        tiles["knowledge_store_head"] = (i or {}).get("entries"); tiles["knowledge_store_ok"] = (i or {}).get("ok")
    rd = _restore_drill()
    if rd is None: al("amber", "restore_drill", "No restore drill has been run yet (weekly cron runs scripts/restore_drill.py).")
    elif not rd["ok"]: al("red", "restore_drill", f"Last restore drill FAILED ({', '.join(rd['failed'])}). Report: backups/{rd['report']}")
    elif rd["age_d"] > 8: al("amber", "restore_drill", f"Last restore drill was {rd['age_d']} days ago (weekly cron).")
    tiles["restore_drill_age_d"] = (rd or {}).get("age_d")
    status = "red" if any(x["level"] == "red" for x in alerts) else "amber" if alerts else "green"
    return {"status": status, "tiles": tiles, "alerts": alerts, "limits": LIMITS, "at": time.time(), "freshness": freshness(tiles, a, kd, ks, rd)}

# Section 17: every displayed metric exposes its source, how fresh it is and whether data is missing. "missing" means the
# source could not be read (the tile shows unknown, never 0); "no_data" means the source was read and holds nothing yet.
TILE_SOURCES = {
    "requests_5m": "request log of every worker (DATA_DIR/run/metrics-*.json, last 5 minutes)", "errors_5m": "same request log",
    "error_rate_pct": "same request log", "p95_ms": "same request log", "workers_reporting": "worker snapshots under DATA_DIR/run",
    "queue_depth": "jobs table (bound database)", "job_workers": "leader heartbeat / this process", "disk_free_mb": "filesystem of DATA_DIR",
    "disk_used_pct": "filesystem of DATA_DIR", "mem_avail_mb": "/proc/meminfo (Linux only)", "backup_age_h": "newest file under DATA_DIR/backups",
    "knowledge_version": "data/knowledge_dataset/integrity.json", "knowledge_store_head": "knowledge store integrity.json",
    "knowledge_store_ok": "knowledge store integrity.json", "restore_drill_age_d": "newest restore_drill_*.json", "role": "this process",
}
def freshness(tiles, agg=None, kd=None, ks=None, rd=None, now=None):
    now = now or time.time(); out = {}
    for k, v in tiles.items():
        st = "missing" if v is None else "ok"
        rec = {"source": TILE_SOURCES.get(k, "computed in this request"), "status": st, "as_of": now if v is not None else None}
        out[k] = rec
    if agg is not None:
        for k in ("requests_5m", "errors_5m", "error_rate_pct", "p95_ms"):
            if k in out:
                out[k]["as_of"] = agg.get("as_of")
                if agg.get("data_status") == "no_data": out[k]["status"] = "no_data"
    if "backup_age_h" in out and tiles.get("backup_age_h") is not None: out["backup_age_h"]["age_h"] = tiles["backup_age_h"]
    if "knowledge_version" in out and kd: out["knowledge_version"]["age_h"] = kd.get("age_h")
    if "restore_drill_age_d" in out and rd: out["restore_drill_age_d"]["age_d"] = rd.get("age_d")
    if "mem_avail_mb" in out and tiles.get("mem_avail_mb") is None: out["mem_avail_mb"]["note"] = "not measured on this platform (no /proc/meminfo)"
    return out
